"""
System builder for orchestrating the complete simulation system construction.

This module coordinates all builders to create a complete, solvated
molecular system and generate the OpenFF Interchange for simulation.
"""

from __future__ import annotations

import logging
import time
from pathlib import Path
from typing import TYPE_CHECKING, Any

from openff.interchange import Interchange
from openff.toolkit import ForceField, Molecule, Topology

if TYPE_CHECKING:
    from polyzymd.config.schema import SimulationConfig

from polyzymd.builders.enzyme import EnzymeBuilder
from polyzymd.builders.interchange_factory import InterchangeFactory
from polyzymd.builders.pdb_identifiers import (
    PDBIdentifierAssigner,
    fix_zero_indexed_residues,
    renumber_chains_sequentially,
)
from polyzymd.builders.polymer import PolymerBuilder
from polyzymd.builders.solvent import SolventBuilder, SolventComposition
from polyzymd.builders.substrate import SubstrateBuilder

LOGGER = logging.getLogger(__name__)


class SystemBuilder:
    """Orchestrator for building complete simulation systems.

    This class coordinates the 5-stage build pipeline:
    1. Enzyme loading and partitioning
    2. Substrate loading and charging
    3. Polymer generation and packing
    4. Solvation with water, ions, and co-solvents
    5. Interchange creation with optimized combining

    The Interchange.combine() optimization is used when polymers are present,
    which significantly speeds up parameterization for systems with many
    unique molecules.

    Example:
        >>> builder = SystemBuilder.from_config(config)
        >>> interchange = builder.build()
        >>> # Or step by step:
        >>> builder = SystemBuilder()
        >>> builder.build_enzyme("enzyme.pdb")
        >>> builder.build_substrate("docked.sdf")
        >>> builder.build_polymers(...)
        >>> builder.solvate()
        >>> interchange = builder.create_interchange()
    """

    def __init__(
        self,
        protein_forcefield: str = "ff14sb_off_impropers_0.0.4.offxml",
        small_molecule_forcefield: str = "openff-2.0.0.offxml",
    ) -> None:
        """Initialize the SystemBuilder.

        Args:
            protein_forcefield: Force field for proteins.
            small_molecule_forcefield: Force field for small molecules.
        """
        self._protein_ff = protein_forcefield
        self._sm_ff = small_molecule_forcefield

        # Sub-builders
        self._enzyme_builder = EnzymeBuilder()
        self._substrate_builder = SubstrateBuilder()
        self._polymer_builder: PolymerBuilder | None = None
        self._solvent_builder = SolventBuilder()

        # State
        self._enzyme_topology: Topology | None = None
        self._substrate_molecule: Molecule | None = None
        self._polymer_molecules: list[Molecule] = []
        self._polymer_counts: list[int] = []
        self._combined_topology: Topology | None = None
        self._solvated_topology: Topology | None = None
        self._interchange: Interchange | None = None
        self._working_dir: Path | None = None

        # Molecule count tracking for PDB chain/residue assignment
        # These are set during build and used by _assign_pdb_identifiers()
        self._n_enzyme_molecules: int = 0
        self._n_substrate_molecules: int = 0
        self._n_polymer_chains: int = 0

    @property
    def interchange(self) -> Interchange | None:
        """Get the created Interchange object."""
        return self._interchange

    @property
    def solvated_topology(self) -> Topology | None:
        """Get the solvated topology."""
        return self._solvated_topology

    @classmethod
    def from_config(cls, config: "SimulationConfig") -> "SystemBuilder":
        """Create a SystemBuilder from a configuration object.

        Args:
            config: SimulationConfig with all system settings.

        Returns:
            Configured SystemBuilder instance.
        """
        builder = cls(
            protein_forcefield=config.force_field.protein,
            small_molecule_forcefield=config.force_field.small_molecule,
        )
        builder._config = config
        return builder

    def build_enzyme(self, pdb_path: str | Path) -> Topology:
        """Build the enzyme component.

        Args:
            pdb_path: Path to enzyme PDB file.

        Returns:
            Enzyme topology.
        """
        self._enzyme_topology = self._enzyme_builder.build(pdb_path)
        self._n_enzyme_molecules = 1
        return self._enzyme_topology

    def build_substrate(
        self,
        sdf_path: str | Path,
        conformer_index: int = 0,
        charge_method: str = "nagl",
        residue_name: str = "LIG",
    ) -> Molecule:
        """Build the substrate component.

        Args:
            sdf_path: Path to docked conformers SDF.
            conformer_index: Index of conformer to use.
            charge_method: Charge assignment method.
            residue_name: 3-letter residue name.

        Returns:
            Charged substrate molecule.
        """
        self._substrate_molecule = self._substrate_builder.build(
            sdf_path=sdf_path,
            conformer_index=conformer_index,
            charge_method=charge_method,
            residue_name=residue_name,
        )
        self._n_substrate_molecules = 1
        return self._substrate_molecule

    def build_polymers(
        self,
        characters: list[str],
        probabilities: list[float],
        length: int,
        count: int,
        type_prefix: str,
        sdf_directory: str | Path | None = None,
        seed: int | None = None,
        # New parameters for dynamic generation
        generation_mode: str = "cached",
        monomer_smiles: dict[str, str] | None = None,
        monomer_names: dict[str, str] | None = None,
        residue_names: dict[str, str] | None = None,
        reactions: Any | None = None,
        charger_type: str = "nagl",
        max_retries: int = 10,
        cache_directory: str | Path | None = None,
    ) -> tuple[list[Molecule], list[int]]:
        """Build polymer components.

        Supports two generation modes:
        - "cached": Load pre-built polymer SDFs from sdf_directory
        - "dynamic": Generate polymers on-the-fly from monomer SMILES

        Args:
            characters: Monomer labels.
            probabilities: Monomer selection probabilities.
            length: Monomers per chain.
            count: Number of polymer chains.
            type_prefix: Filename prefix.
            sdf_directory: Directory with pre-built polymer SDFs (cached mode).
            seed: Random seed for reproducibility.
            generation_mode: "cached" or "dynamic".
            monomer_smiles: Dict of monomer name -> SMILES (dynamic mode).
            monomer_names: Dict of label -> monomer name (dynamic mode).
            residue_names: Dict of monomer name -> 3-char residue name.
            reactions: ReactionConfig with ATRP reaction paths (dynamic mode).
            charger_type: Charge method ("nagl", "espaloma", "am1bcc").
            max_retries: Max retries for polymer generation.
            cache_directory: Directory for caching generated polymers.

        Returns:
            Tuple of (unique polymer molecules, counts).
        """
        self._polymer_builder = PolymerBuilder(
            characters=characters,
            probabilities=probabilities,
            length=length,
            type_prefix=type_prefix,
            sdf_directory=sdf_directory,
            cache_directory=cache_directory,
            generation_mode=generation_mode,
            monomer_smiles=monomer_smiles,
            monomer_names=monomer_names,
            residue_names=residue_names,
            reactions=reactions,
            charger_type=charger_type,
            max_retries=max_retries,
        )

        molecules, counts = self._polymer_builder.build(count=count, seed=seed)
        self._polymer_molecules = molecules
        self._polymer_counts = counts
        self._n_polymer_chains = sum(counts)

        return molecules, counts

    def combine_solutes(self) -> Topology:
        """Combine enzyme, substrate, and polymers into a single topology.

        Returns:
            Combined topology ready for solvation.

        Raises:
            RuntimeError: If enzyme has not been built.
        """
        if self._enzyme_topology is None:
            raise RuntimeError("Enzyme must be built before combining solutes")

        LOGGER.info("Combining solute components")

        # Start with enzyme
        molecules = [self._enzyme_topology.molecule(0)]

        # Add substrate if present
        if self._substrate_molecule is not None:
            molecules.append(self._substrate_molecule)

        # Create combined topology
        self._combined_topology = Topology.from_molecules(molecules)

        # Re-number chains
        self._renumber_chains(self._combined_topology)

        LOGGER.info(
            f"Combined topology: {self._combined_topology.n_molecules} molecules, "
            f"{self._combined_topology.n_atoms} atoms"
        )

        return self._combined_topology

    def pack_polymers(
        self,
        padding: float = 2.0,
        tolerance: float = 2.0,
        movebadrandom: bool = False,
        working_directory: str | Path | None = None,
        box_vectors_nm: list[float] | None = None,
    ) -> Topology:
        """Pack polymers around the combined solute topology.

        Args:
            padding: Box padding in nm. Larger values give polymers more room
                and can significantly speed up PACKMOL convergence.  Ignored
                when *box_vectors_nm* is provided.
            tolerance: PACKMOL tolerance in Angstrom.
            movebadrandom: When True, pass the ``movebadrandom`` keyword to
                PACKMOL. Improves convergence for dense or heterogeneous
                polymer systems (many unique chain types) by placing
                badly-packed molecules at random positions in the box.
            working_directory: Directory for PACKMOL files.
            box_vectors_nm: Optional explicit box dimensions ``[Lx, Ly, Lz]``
                in nanometers.  When provided, overrides the auto-computed
                bounding box + *padding*.  The protein is centered at the
                midpoint of this box.

        Returns:
            Topology with polymers packed.

        Raises:
            RuntimeError: If solutes not combined or no polymers built.
        """
        if self._combined_topology is None:
            self.combine_solutes()

        if not self._polymer_molecules:
            LOGGER.info("No polymers to pack, returning combined topology")
            return self._combined_topology

        import numpy as np
        from openff.units import Quantity

        from polyzymd.utils import boxvectors
        from polyzymd.utils.packmol import pack_polymers as _pack_polymers

        # Calculate box vectors — explicit override or auto from bbox + padding
        if box_vectors_nm is not None:
            LOGGER.info(
                f"Using explicit box vectors: "
                f"[{box_vectors_nm[0]:.2f}, {box_vectors_nm[1]:.2f}, "
                f"{box_vectors_nm[2]:.2f}] nm"
            )
            box_vecs = Quantity(np.diag(box_vectors_nm), "nanometer")
        else:
            padding_qty = Quantity(padding, "nanometer")
            min_box_vecs = boxvectors.get_topology_bbox(self._combined_topology)
            box_vecs = boxvectors.pad_box_vectors_uniform(min_box_vecs, padding_qty)

        LOGGER.info(
            f"Packing {sum(self._polymer_counts)} polymer chains "
            f"({len(self._polymer_molecules)} unique types), "
            f"tolerance={tolerance} A" + (" [movebadrandom]" if movebadrandom else "")
        )

        # Pack polymers using our custom PACKMOL runner (supports movebadrandom)
        packed_top = _pack_polymers(
            molecules=self._polymer_molecules,
            number_of_copies=self._polymer_counts,
            solute=self._combined_topology,
            box_vectors=box_vecs,
            tolerance_angstrom=tolerance,
            movebadrandom=movebadrandom,
            working_directory=str(working_directory) if working_directory else None,
            retain_working_files=True,
        )

        # Re-number chains
        self._renumber_chains(packed_top)

        self._combined_topology = packed_top

        LOGGER.info(f"Packed topology: {packed_top.n_atoms} atoms")

        return packed_top

    def solvate(
        self,
        composition: SolventComposition | None = None,
        padding: float = 0.9,
        box_shape: str = "rhombic_dodecahedron",
    ) -> Topology:
        """Solvate the system with water and ions.

        Args:
            composition: Solvent composition specification.
            padding: Box padding in nm.
            box_shape: Box geometry.

        Returns:
            Solvated topology.

        Raises:
            RuntimeError: If solutes not combined.
        """
        if self._combined_topology is None:
            self.combine_solutes()

        LOGGER.info("Solvating system")

        self._solvated_topology = self._solvent_builder.solvate(
            topology=self._combined_topology,
            composition=composition,
            padding=padding,
            box_shape=box_shape,
        )

        return self._solvated_topology

    def create_interchange(
        self,
        use_optimized_combining: bool = True,
        use_batched_combining: bool = False,
    ) -> Interchange:
        """Create the OpenFF Interchange for simulation.

        By default, passes the entire solvated topology to a single
        ``ForceField.create_interchange()`` call.  OpenFF's internal
        ``identical_molecule_groups`` mechanism deduplicates SMIRKS
        matching and charge assignment so that work scales with the
        number of *unique* molecule types, not total molecules.

        Pre-computed charges are supplied via ``charge_from_molecules``
        for water, polymers, substrate, and co-solvents so that no
        AM1BCC calculations are triggered at runtime.

        The legacy batched approach (multiple ``create_interchange()``
        calls joined by ``Interchange.combine()``) is available via
        ``use_batched_combining=True`` for A/B benchmarking.

        Args:
            use_optimized_combining: Unused, kept for backward compat.
            use_batched_combining: If True, use the legacy batched +
                serial-combine code path instead of a single call.

        Returns:
            OpenFF Interchange object.

        Raises:
            RuntimeError: If system not solvated.
        """
        if self._solvated_topology is None:
            raise RuntimeError("System must be solvated before creating Interchange")

        from polyzymd.data.solvent_molecules import get_solvent_molecule

        LOGGER.info("Creating Interchange")

        # Use PolyzyMD's cached water molecule for consistency with the
        # charges baked into solvated_system.pdb.
        water_model = "tip3p"
        if self._solvent_builder._composition:
            water_model = self._solvent_builder._composition.water_model
        water_mol = get_solvent_molecule(water_model)

        co_solvent_molecules: list[Molecule] = []
        if self._solvent_builder._composition:
            for cosolvent in self._solvent_builder._composition.co_solvents:
                if cosolvent.molecule is not None:
                    co_solvent_molecules.append(cosolvent.molecule)

        factory = InterchangeFactory(self._protein_ff, self._sm_ff)
        self._interchange = factory.create(
            self._solvated_topology,
            water_mol,
            polymer_molecules=self._polymer_molecules,
            substrate_molecule=self._substrate_molecule,
            co_solvent_molecules=co_solvent_molecules,
            smiles_to_display_name=self._build_display_name_hints(),
            use_batched_combining=use_batched_combining,
        )

        LOGGER.info("Interchange created successfully")

        return self._interchange

    def _build_display_name_hints(self) -> dict[str, str]:
        """Build SMILES -> friendly name mapping for logging.

        Creates a mapping from molecule SMILES to human-readable names for
        use in log messages during Interchange creation (batched path only).

        Example output::

            {
                "[large-enzyme-smiles]": "LipA",
                "[substrate-smiles]": "ResorufinButyrate",
                "[polymer-smiles]": "EGPMA-SBMA_AAABA",
                "CS(=O)C": "dmso",
            }
        """
        name_map: dict[str, str] = {}
        config = getattr(self, "_config", None)

        if self._enzyme_topology:
            enzyme_smiles = self._enzyme_topology.molecule(0).to_smiles()
            if config and hasattr(config, "enzyme") and config.enzyme:
                name_map[enzyme_smiles] = config.enzyme.name
            else:
                name_map[enzyme_smiles] = "Enzyme"

        if self._substrate_molecule:
            substrate_smiles = self._substrate_molecule.to_smiles()
            if config and hasattr(config, "substrate") and config.substrate:
                name_map[substrate_smiles] = config.substrate.name
            else:
                name_map[substrate_smiles] = "Substrate"

        if self._polymer_builder:
            for sequence, mol in self._polymer_builder.loaded_molecules.items():
                polymer_smiles = mol.to_smiles()
                name_map[polymer_smiles] = f"{self._polymer_builder._type_prefix}_{sequence}"

        if self._solvent_builder._composition:
            for cosolvent in self._solvent_builder._composition.co_solvents:
                if cosolvent.molecule is not None:
                    cosolvent_smiles = cosolvent.molecule.to_smiles()
                    name_map[cosolvent_smiles] = cosolvent.name

        return name_map

    def _renumber_chains(self, topology: Topology) -> None:
        """Legacy: assign sequential 1-indexed chain IDs to each molecule.

        For PDB-compliant output, use :meth:`_assign_pdb_identifiers` which
        is called by :meth:`save_topology`.

        Parameters
        ----------
        topology : Topology
            Topology to modify in place.
        """
        renumber_chains_sequentially(topology)

    def _assign_pdb_identifiers(self) -> None:
        """Assign PDB-compliant chain IDs and residue numbers to the solvated topology.

        Delegates to :class:`PDBIdentifierAssigner`. See that class's docstring
        for the full chain convention (A=protein, B=substrate, C=polymer,
        D+=solvent) and overflow handling.

        Raises
        ------
        RuntimeError
            If no solvated topology exists (call :meth:`solvate` first).
        """
        if self._solvated_topology is None:
            raise RuntimeError("No solvated topology. Call solvate() first.")

        PDBIdentifierAssigner(
            n_enzyme_molecules=self._n_enzyme_molecules,
            n_substrate_molecules=self._n_substrate_molecules,
            n_polymer_chains=self._n_polymer_chains,
        ).assign(self._solvated_topology)

    def save_topology(
        self,
        path: str | Path,
        topology: Topology | None = None,
    ) -> None:
        """Save a topology to PDB file.

        Assigns PDB-compliant chain IDs and residue numbers before writing
        to ensure downstream analysis tools can uniquely identify all atoms.

        Args:
            path: Output path.
            topology: Topology to save (defaults to solvated).
        """
        if topology is None:
            topology = self._solvated_topology

        if topology is None:
            raise RuntimeError("No topology to save")

        # Assign PDB-compliant identifiers before writing
        # This ensures unique (chain_id, residue_number, atom_name) tuples
        if topology is self._solvated_topology:
            self._assign_pdb_identifiers()

        path = Path(path)
        topology.to_file(str(path), keep_ids=True)
        LOGGER.info(f"Saved topology to {path}")

    def build_from_config(
        self,
        config: "SimulationConfig",
        working_dir: str | Path | None = None,
        polymer_seed: int | None = None,
    ) -> Interchange:
        """Build the complete system from a configuration.

        This is the main entry point for config-driven builds.

        Args:
            config: SimulationConfig with all settings.
            working_dir: Working directory for output files.
            polymer_seed: Random seed for polymer generation. This is used as a
                fallback if config.polymers.random_seed is not set.

        Returns:
            OpenFF Interchange ready for simulation.
        """
        self._working_dir = Path(working_dir) if working_dir else None

        # 1. Build enzyme
        LOGGER.info(f"Building enzyme: {config.enzyme.name}")
        self.build_enzyme(config.enzyme.pdb_path)

        # 2. Build substrate (if configured)
        if config.substrate:
            LOGGER.info(f"Building substrate: {config.substrate.name}")
            self._substrate_builder.build_from_config(config.substrate)
            self._substrate_molecule = self._substrate_builder.molecule
            self._n_substrate_molecules = 1

        # 3. Combine enzyme + substrate
        self.combine_solutes()

        # 4. Build and pack polymers (if configured)
        if config.polymers and config.polymers.enabled:
            LOGGER.info(f"Building polymers: {config.polymers.type_prefix}")

            characters = [m.label for m in config.polymers.monomers]
            probabilities = [m.probability for m in config.polymers.monomers]

            # Determine effective seed: config.random_seed takes precedence over polymer_seed
            effective_seed = config.polymers.random_seed
            if effective_seed is None:
                effective_seed = polymer_seed
            LOGGER.info(f"Using polymer random seed: {effective_seed}")

            # Extract dynamic mode parameters if applicable
            generation_mode = config.polymers.generation_mode.value
            monomer_smiles = None
            monomer_names = None
            residue_names = None
            reactions = None

            if generation_mode == "dynamic":
                # Build monomer_smiles: name -> SMILES
                monomer_smiles = {
                    m.name: m.smiles for m in config.polymers.monomers if m.smiles is not None
                }
                # Build monomer_names: label -> name
                monomer_names = {m.label: m.name for m in config.polymers.monomers}
                # Build residue_names: name -> 3-char residue name
                residue_names = {
                    m.name: m.residue_name
                    for m in config.polymers.monomers
                    if m.residue_name is not None
                }
                # Get reaction config
                reactions = config.polymers.reactions

                LOGGER.info(
                    f"Dynamic mode: monomers={list(monomer_smiles.keys())}, "
                    f"charger={config.polymers.charger.value}"
                )

            self.build_polymers(
                characters=characters,
                probabilities=probabilities,
                length=config.polymers.length,
                count=config.polymers.count,
                type_prefix=config.polymers.type_prefix,
                sdf_directory=config.polymers.sdf_directory,
                seed=effective_seed,
                generation_mode=generation_mode,
                monomer_smiles=monomer_smiles,
                monomer_names=monomer_names,
                residue_names=residue_names,
                reactions=reactions,
                charger_type=config.polymers.charger.value,
                max_retries=config.polymers.max_retries,
                cache_directory=config.polymers.cache_directory,
            )

            # Get packing config (uses defaults if not specified)
            packing = config.polymers.packing
            self.pack_polymers(
                padding=packing.padding,
                tolerance=packing.tolerance,
                movebadrandom=packing.movebadrandom,
                working_directory=self._working_dir,
            )

        # 5. Solvate
        LOGGER.info("Solvating system")
        self._solvent_builder.solvate_from_config(self._combined_topology, config.solvent)
        self._solvated_topology = self._solvent_builder.solvated_topology

        # Save solvated PDB if working dir specified
        if self._working_dir:
            self._working_dir.mkdir(parents=True, exist_ok=True)
            pdb_path = self._working_dir / "solvated_system.pdb"
            self.save_topology(pdb_path)

        # 6. Create Interchange
        use_optimized = config.polymers is not None and config.polymers.enabled
        self.create_interchange(use_optimized_combining=use_optimized)

        return self._interchange

    def get_openmm_components(self) -> tuple[Any, Any, Any]:
        """Extract OpenMM components from the Interchange.

        Returns:
            Tuple of (topology, system, positions).

        Raises:
            RuntimeError: If Interchange not created.
        """
        if self._interchange is None:
            raise RuntimeError("Interchange not created. Call create_interchange() first.")

        from openff.interchange.interop.openmm._positions import to_openmm_positions

        t0 = time.perf_counter()
        omm_topology = self._interchange.to_openmm_topology()
        t_topo = time.perf_counter() - t0
        LOGGER.info("  to_openmm_topology: %.1fs", t_topo)

        t0 = time.perf_counter()
        omm_system = self._interchange.to_openmm(combine_nonbonded_forces=True)
        t_sys = time.perf_counter() - t0
        LOGGER.info("  to_openmm (system): %.1fs", t_sys)

        t0 = time.perf_counter()
        omm_positions = to_openmm_positions(self._interchange, include_virtual_sites=True)
        t_pos = time.perf_counter() - t0
        LOGGER.info("  to_openmm_positions: %.1fs", t_pos)

        LOGGER.info(
            "  OpenMM extraction total: %.1fs (topo=%.1f, sys=%.1f, pos=%.1f)",
            t_topo + t_sys + t_pos,
            t_topo,
            t_sys,
            t_pos,
        )

        return omm_topology, omm_system, omm_positions

    def export_to_gromacs(
        self,
        output_dir: str | Path,
        prefix: str | None = None,
        gmx_command: str = "gmx",
        generate_mdps: bool = True,
    ) -> dict[str, Any]:
        """Export the system to GROMACS format with full simulation setup.

        Generates a complete GROMACS simulation setup including:
        - .gro (coordinates) and .top (topology) files
        - MDP files for energy minimization, equilibration, and production
        - Position restraint files for equilibration stages
        - Run script for executing the full workflow

        The topology is split into separate .itp files for each molecule type
        (monolithic=False), which is cleaner for multi-component systems.

        MDP files are generated from config.yaml parameters to match OpenMM
        simulation settings (temperature, pressure, duration, etc.). OpenFF
        defaults are used for force field parameters (rcoulomb=0.9, rvdw=0.9,
        PME, etc.) to ensure 1:1 parity with OpenMM.

        Args:
            output_dir: Directory to write GROMACS files. Will be created if it
                doesn't exist.
            prefix: Filename prefix for output files. If None, generates a
                descriptive name from the config (e.g., "LipA_EGPMA-SBMA").
            gmx_command: GROMACS command/path for the run script (default "gmx").
            generate_mdps: If True (default), generate MDP files from config.
                If False, only export coordinates and topology.

        Returns:
            Dictionary with paths to generated files:
            - "gro": Path to coordinate file
            - "top": Path to topology file
            - "em_mdp": Path to energy minimization MDP (if generate_mdps=True)
            - "eq_mdps": List of equilibration MDP paths (if generate_mdps=True)
            - "prod_mdp": Path to production MDP (if generate_mdps=True)
            - "posres": Dict of position restraint files (if applicable)
            - "run_script": Path to run script (if generate_mdps=True)

        Raises:
            RuntimeError: If Interchange has not been created.

        Example:
            >>> builder = SystemBuilder.from_config(config)
            >>> builder.build_from_config(config, working_dir)
            >>> result = builder.export_to_gromacs(
            ...     output_dir="gromacs/",
            ...     prefix="my_system"
            ... )
            >>> print(f"Run: cd {result['gro'].parent} && ./{result['run_script'].name}")
        """
        if self._interchange is None:
            raise RuntimeError(
                "Interchange not created. Call create_interchange() or build_from_config() first."
            )

        output_dir = Path(output_dir)
        output_dir.mkdir(parents=True, exist_ok=True)

        # Generate prefix from config if not provided
        if prefix is None:
            prefix = self._generate_gromacs_prefix()

        LOGGER.info(f"Exporting to GROMACS format: {output_dir / prefix}.*")

        # Check if we have config for MDP generation
        config = getattr(self, "_config", None)

        if generate_mdps and config is not None:
            # Use GromacsExporter for full export with MDP generation
            from polyzymd.exporters.gromacs import GromacsExporter

            # Get component info for position restraints
            try:
                component_info = self.get_component_info()
            except RuntimeError:
                component_info = None
                LOGGER.warning(
                    "Could not get component info for position restraints. "
                    "Position restraint files will not be generated."
                )

            exporter = GromacsExporter(
                interchange=self._interchange,
                config=config,
                component_info=component_info,
            )

            result = exporter.export(
                output_dir=output_dir,
                prefix=prefix,
                gmx_command=gmx_command,
            )

            return result
        else:
            # Legacy mode: just export coordinates and topology
            return self._export_gromacs_minimal(output_dir, prefix)

    def _export_gromacs_minimal(
        self,
        output_dir: Path,
        prefix: str,
    ) -> dict[str, Any]:
        """Export minimal GROMACS files (coordinates and topology only).

        This is the legacy export mode used when no config is available
        or when generate_mdps=False.

        Args:
            output_dir: Output directory.
            prefix: Filename prefix.

        Returns:
            Dictionary with gro and top paths.
        """
        # Fix 0-indexed residues (GROMACS requires 1-indexed)
        self._fix_zero_indexed_residues()

        # Export using OpenFF Interchange
        output_prefix = str(output_dir / prefix)
        self._interchange.to_gromacs(
            prefix=output_prefix,
            monolithic=False,
            _merge_atom_types=True,
        )

        gro_path = output_dir / f"{prefix}.gro"
        top_path = output_dir / f"{prefix}.top"
        mdp_path = output_dir / f"{prefix}.mdp"

        LOGGER.info("Generated GROMACS files:")
        LOGGER.info(f"  Coordinates: {gro_path}")
        LOGGER.info(f"  Topology:    {top_path}")
        LOGGER.info(f"  MDP stub:    {mdp_path}")
        LOGGER.info("")
        LOGGER.info("Note: The .mdp file is a stub for single-point energy calculation.")
        LOGGER.info("For MD simulations, use generate_mdps=True with a config file,")
        LOGGER.info("or create custom MDP files.")

        return {
            "gro": gro_path,
            "top": top_path,
            "mdp_stub": mdp_path,
        }

    def _generate_gromacs_prefix(self) -> str:
        """Generate a descriptive filename prefix from the config.

        Creates a prefix in the format: {enzyme_name}_{polymer_prefix}
        Falls back to "system" if config information is not available.

        Returns:
            Filename prefix string (without extension).
        """
        parts = []

        # Get enzyme name from config
        config = getattr(self, "_config", None)
        if config and hasattr(config, "enzyme") and config.enzyme:
            parts.append(config.enzyme.name)

        # Get polymer type prefix from config
        if config and hasattr(config, "polymers") and config.polymers:
            if config.polymers.enabled and config.polymers.type_prefix:
                parts.append(config.polymers.type_prefix)

        if parts:
            return "_".join(parts)
        else:
            return "system"

    def _fix_zero_indexed_residues(self) -> None:
        """Fix 0-indexed residues in the topology for GROMACS compatibility.

        Delegates to :func:`polyzymd.builders.pdb_identifiers.fix_zero_indexed_residues`.
        """
        if self._interchange is None:
            return
        fix_zero_indexed_residues(self._interchange.topology)

    def get_component_info(self) -> "SystemComponentInfo":
        """Get system component information for atom group resolution.

        This method returns a SystemComponentInfo dataclass containing the
        atom counts and chain assignments for each system component (protein,
        substrate, polymers, solvent). This information is needed by the
        AtomGroupResolver to resolve predefined atom group names to indices.

        Returns:
            SystemComponentInfo with atom counts and chain assignments

        Raises:
            RuntimeError: If solvated topology not created.
        """
        from polyzymd.core.atom_groups import SystemComponentInfo

        if self._solvated_topology is None:
            raise RuntimeError("No solvated topology. Call solvate() first.")

        # Count atoms per component from topology
        n_protein_atoms = 0
        n_substrate_atoms = 0
        n_polymer_atoms = 0

        mol_idx = 0

        # Protein atoms
        for _ in range(self._n_enzyme_molecules):
            mol = self._solvated_topology.molecule(mol_idx)
            n_protein_atoms += mol.n_atoms
            mol_idx += 1

        # Substrate atoms
        for _ in range(self._n_substrate_molecules):
            mol = self._solvated_topology.molecule(mol_idx)
            n_substrate_atoms += mol.n_atoms
            mol_idx += 1

        # Polymer atoms
        for _ in range(self._n_polymer_chains):
            mol = self._solvated_topology.molecule(mol_idx)
            n_polymer_atoms += mol.n_atoms
            mol_idx += 1

        LOGGER.debug(
            f"Component info: protein={n_protein_atoms} atoms, "
            f"substrate={n_substrate_atoms} atoms, polymer={n_polymer_atoms} atoms"
        )

        return SystemComponentInfo(
            n_protein_atoms=n_protein_atoms,
            n_substrate_atoms=n_substrate_atoms,
            n_polymer_atoms=n_polymer_atoms,
            protein_chain_id="A",
            substrate_chain_id="B",
            polymer_chain_id="C",
            solvent_start_chain_id="D",
        )
