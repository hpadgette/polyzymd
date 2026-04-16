"""OpenFF Interchange construction from a parameterized topology.

This module extracts the Interchange-building logic out of
:class:`~polyzymd.builders.system_builder.SystemBuilder` so the orchestrator
can stay focused on pipeline coordination.

The factory offers two code paths:

* **Single-call** (default): one ``ForceField.create_interchange()`` call on
  the full topology. OpenFF's internal ``identical_molecule_groups``
  mechanism makes work scale with the number of *unique* molecule types.
* **Batched**: the legacy "batch by contiguous same-SMILES run then
  ``Interchange.combine()`` serially" path, kept for A/B benchmarking.

Both paths supply pre-computed charges via ``charge_from_molecules`` so no
AM1BCC calculations are triggered at runtime.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Sequence

from openff.interchange import Interchange
from openff.toolkit import ForceField, Molecule, Topology

LOGGER = logging.getLogger(__name__)


class InterchangeFactory:
    """Build an OpenFF ``Interchange`` from a solvated topology.

    Parameters
    ----------
    protein_forcefield : str
        Force field for proteins (e.g. ``ff14sb_off_impropers_0.0.4.offxml``).
    small_molecule_forcefield : str
        Force field for small molecules (e.g. ``openff-2.0.0.offxml``).
    """

    def __init__(
        self,
        protein_forcefield: str,
        small_molecule_forcefield: str,
    ) -> None:
        self._protein_ff = protein_forcefield
        self._sm_ff = small_molecule_forcefield

    def create(
        self,
        solvated_topology: Topology,
        water_mol: Molecule,
        *,
        polymer_molecules: Sequence[Molecule] = (),
        substrate_molecule: Molecule | None = None,
        co_solvent_molecules: Sequence[Molecule] = (),
        smiles_to_display_name: dict[str, str] | None = None,
        use_batched_combining: bool = False,
    ) -> Interchange:
        """Create an ``Interchange`` for the given solvated topology.

        Parameters
        ----------
        solvated_topology : Topology
            Fully solvated OpenFF topology with box vectors set.
        water_mol : Molecule
            Water molecule with pre-computed charges (matches topology waters).
        polymer_molecules : Sequence[Molecule], optional
            Unique polymer template molecules with pre-computed charges.
        substrate_molecule : Molecule | None, optional
            Substrate template molecule with pre-computed charges.
        co_solvent_molecules : Sequence[Molecule], optional
            Co-solvent template molecules with pre-computed charges.
        smiles_to_display_name : dict[str, str] | None, optional
            Mapping from SMILES to human-readable names, used for logging in
            the batched path. Ignored when ``use_batched_combining`` is False.
        use_batched_combining : bool, default False
            If True, use the legacy batched + serial-combine path. The
            default single-call path is much faster for large systems.

        Returns
        -------
        Interchange
            Parameterized Interchange with box vectors set.
        """
        ff = ForceField(self._protein_ff, self._sm_ff)

        if use_batched_combining:
            LOGGER.info("Using BATCHED approach (multiple create + serial combine)")
            return self._create_batched(
                ff,
                solvated_topology,
                water_mol,
                polymer_molecules=polymer_molecules,
                substrate_molecule=substrate_molecule,
                co_solvent_molecules=co_solvent_molecules,
                smiles_to_display_name=smiles_to_display_name or {},
            )

        LOGGER.info("Using SINGLE-CALL approach (one create_interchange, no combine)")
        return self._create_single_call(
            ff,
            solvated_topology,
            water_mol,
            polymer_molecules=polymer_molecules,
            substrate_molecule=substrate_molecule,
            co_solvent_molecules=co_solvent_molecules,
        )

    @staticmethod
    def _build_charge_templates(
        water_mol: Molecule,
        polymer_molecules: Sequence[Molecule],
        substrate_molecule: Molecule | None,
        co_solvent_molecules: Sequence[Molecule],
    ) -> dict[str, Molecule]:
        """Build SMILES -> charged template mapping.

        Deduplicates polymers by SMILES so each unique species contributes a
        single charge template.
        """
        smiles_to_template: dict[str, Molecule] = {water_mol.to_smiles(): water_mol}

        for mol in polymer_molecules:
            smiles_to_template.setdefault(mol.to_smiles(), mol)

        if substrate_molecule is not None:
            smiles_to_template[substrate_molecule.to_smiles()] = substrate_molecule

        for mol in co_solvent_molecules:
            smiles_to_template[mol.to_smiles()] = mol

        return smiles_to_template

    def _create_single_call(
        self,
        ff: ForceField,
        solvated_topology: Topology,
        water_mol: Molecule,
        *,
        polymer_molecules: Sequence[Molecule],
        substrate_molecule: Molecule | None,
        co_solvent_molecules: Sequence[Molecule],
    ) -> Interchange:
        """Create Interchange with a single ``ForceField.create_interchange()`` call.

        Passes the entire solvated topology at once. OpenFF internally groups
        identical molecules (``Topology.identical_molecule_groups``) so SMIRKS
        matching and charge assignment scale with the number of *unique*
        molecule types, not total molecules. This avoids
        ``Interchange.combine()`` entirely, previously the dominant
        bottleneck (84 min for a 308 K-atom system).
        """
        # Build charge templates: one per unique species, order = water, polymers, substrate, co-solvents.
        t0 = time.perf_counter()
        charge_from: list[Molecule] = [water_mol]

        seen_smiles: set[str] = set()
        for mol in polymer_molecules:
            smi = mol.to_smiles()
            if smi not in seen_smiles:
                charge_from.append(mol)
                seen_smiles.add(smi)

        if substrate_molecule is not None:
            charge_from.append(substrate_molecule)

        for mol in co_solvent_molecules:
            charge_from.append(mol)

        LOGGER.info(
            f"Charge templates: {len(charge_from)} "
            f"(water + {len(seen_smiles)} polymer type(s) + substrate + co-solvents)"
        )
        LOGGER.info(f"  Template prep took {time.perf_counter() - t0:.1f}s")

        # Single parameterization call
        t1 = time.perf_counter()
        LOGGER.info(
            f"Calling ff.create_interchange() on full topology "
            f"({solvated_topology.n_molecules} molecules, "
            f"{solvated_topology.n_atoms} atoms) ..."
        )

        # Suppress per-atom INFO logging from OpenFF's LibraryCharges handler.
        # It emits one line per atom during charge assignment (~200K lines for
        # a typical solvated system), which floods logs without adding value.
        _nonbonded_logger = logging.getLogger("openff.interchange.smirnoff._nonbonded")
        _prev_level = _nonbonded_logger.level
        _nonbonded_logger.setLevel(logging.WARNING)
        try:
            interchange = ff.create_interchange(
                solvated_topology,
                charge_from_molecules=charge_from,
            )
        finally:
            _nonbonded_logger.setLevel(_prev_level)

        t2 = time.perf_counter()
        LOGGER.info(f"  create_interchange() completed in {t2 - t1:.1f}s")

        # Set box vectors
        interchange.box = solvated_topology.box_vectors

        return interchange

    def _create_batched(
        self,
        ff: ForceField,
        solvated_topology: Topology,
        water_mol: Molecule,
        *,
        polymer_molecules: Sequence[Molecule],
        substrate_molecule: Molecule | None,
        co_solvent_molecules: Sequence[Molecule],
        smiles_to_display_name: dict[str, str],
    ) -> Interchange:
        """Create Interchange using batched molecule processing with preserved order.

        Batches molecules by type for efficiency while preserving the exact
        molecule order from ``solvated_topology``. This is critical for DCD
        trajectory compatibility — the atom order in the Interchange must
        match the atom order in ``solvated_system.pdb``.

        Batching strategy:

        1. Build an ``id(molecule) -> SMILES`` cache in ONE pass (avoids
           calling ``to_smiles()`` three separate times per molecule).
        2. Parameterize each unique molecule type ONCE (cache parameters).
        3. Create individual Interchanges in original topology order,
           grouping consecutive same-type molecules into single batches.
        4. Combine Interchanges using a serial left-fold to preserve order.

        Note
        ----
        When combining Interchanges from molecules parameterized by different
        force fields (e.g., ff14SB for proteins + OpenFF 2.0 for small
        molecules), you may see "Key collision with different parameters"
        warnings. This is expected behavior — the same SMIRKS pattern can
        have different parameters in different force fields. OpenFF handles
        this by appending ``_DUPLICATE`` to the key. See OpenFF's "Sharp
        Edges" documentation:
        https://docs.openforcefield.org/projects/interchange/en/stable/using/edges.html
        """
        LOGGER.info("Using batched Interchange creation (preserving molecule order)")

        smiles_to_template = self._build_charge_templates(
            water_mol,
            polymer_molecules,
            substrate_molecule,
            co_solvent_molecules,
        )

        # ── Step 0: Cache to_smiles() for every molecule in ONE pass ──
        # molecule.to_smiles() is expensive; previous code called it 3×.
        t0 = time.perf_counter()
        mol_id_to_smiles: dict[int, str] = {}
        smiles_counts: dict[str, int] = {}
        first_mol_for_smiles: dict[str, Molecule] = {}

        for molecule in solvated_topology.molecules:
            mid = id(molecule)
            mol_smiles = molecule.to_smiles()
            mol_id_to_smiles[mid] = mol_smiles
            smiles_counts[mol_smiles] = smiles_counts.get(mol_smiles, 0) + 1
            if mol_smiles not in first_mol_for_smiles:
                first_mol_for_smiles[mol_smiles] = molecule

        LOGGER.info(
            f"SMILES cache built in {time.perf_counter() - t0:.1f}s "
            f"({len(mol_id_to_smiles)} molecules, {len(smiles_counts)} unique types)"
        )

        # ── Step 1: Prepare per-type metadata (no parameterisation yet) ──
        smiles_info: dict[str, dict] = {}
        for mol_smiles, count in smiles_counts.items():
            display_name = smiles_to_display_name.get(mol_smiles, mol_smiles[:50] + "...")
            LOGGER.info(f"  {display_name}: {count} instance(s)")

            charge_from: list[Molecule] = []
            if mol_smiles in smiles_to_template:
                charge_from = [smiles_to_template[mol_smiles]]

            smiles_info[mol_smiles] = {
                "template": first_mol_for_smiles[mol_smiles],
                "charge_from": charge_from,
                "display_name": display_name,
            }

        # ── Step 2: Create Interchanges in ORIGINAL TOPOLOGY ORDER ──
        # Group consecutive molecules of the same type into single batches.
        t1 = time.perf_counter()
        all_interchanges: list[Interchange] = []
        interchange_names: list[str] = []

        current_smiles: str | None = None
        current_batch: list[Molecule] = []

        def flush_batch() -> None:
            """Create interchange for current batch and add to list."""
            nonlocal current_batch, current_smiles
            if not current_batch:
                return

            info = smiles_info[current_smiles]
            display_name = info["display_name"]
            charge_from = info["charge_from"]

            LOGGER.debug(f"Creating Interchange for {len(current_batch)} {display_name}")

            inc = ff.create_interchange(
                topology=current_batch,
                charge_from_molecules=charge_from,
            )
            all_interchanges.append(inc)
            interchange_names.append(f"{len(current_batch)}x {display_name}")

            current_batch = []

        for molecule in solvated_topology.molecules:
            mol_smiles = mol_id_to_smiles[id(molecule)]

            if mol_smiles != current_smiles:
                flush_batch()
                current_smiles = mol_smiles

            current_batch.append(molecule)

        flush_batch()

        t2 = time.perf_counter()
        LOGGER.info(f"Created {len(all_interchanges)} Interchange batch(es) in {t2 - t1:.1f}s")
        if len(interchange_names) <= 10:
            LOGGER.info(f"  Batches: {', '.join(interchange_names)}")
        else:
            LOGGER.info(f"  First 5: {', '.join(interchange_names[:5])}")
            LOGGER.info(f"  Last 5: {', '.join(interchange_names[-5:])}")

        if not all_interchanges:
            raise RuntimeError("No molecules found in solvated topology")

        # ── Step 3: Serial combine (preserving order) ──
        # OpenFF Interchange.combine() creates _DUPLICATE parameter keys when
        # SMIRKS patterns resolve to different force constants in different
        # molecular contexts. Combining two objects that *both* contain
        # _DUPLICATE keys raises UnsupportedCombinationError, which rules out
        # tree-based (pairwise) reduction. We therefore keep the serial
        # left-fold: combined = ((A + B) + C) + D.
        #
        # The O(N²) cost is mitigated by having very few batches (one per
        # contiguous same-SMILES run), typically 5-10 for a solvated system.
        combined = all_interchanges[0]
        for idx, inc in enumerate(all_interchanges[1:], 1):
            t_step = time.perf_counter()
            combined = combined.combine(inc)
            elapsed = time.perf_counter() - t_step
            LOGGER.info(
                f"  Combined batch {idx}/{len(all_interchanges) - 1} "
                f"({interchange_names[idx]}) in {elapsed:.1f}s"
            )

        t3 = time.perf_counter()
        LOGGER.info(f"Interchange combination complete ({t3 - t2:.1f}s total)")

        # Reset box vectors
        combined.box = solvated_topology.box_vectors

        return combined
