"""PDB-compliant chain ID and residue number assignment.

Extracted from :class:`polyzymd.builders.system_builder.SystemBuilder` to
separate topology metadata assignment from system construction. The assigner
mutates per-atom ``metadata['chain_id']`` and ``metadata['residue_number']``
in place.

Chain convention (fixed regardless of component presence):

- Chain A: protein (preserves original residue numbers from input PDB)
- Chain B: substrate (residue 1; letter reserved even if no substrate)
- Chain C: polymers (preserves per-monomer residue numbers, continues across chains)
- Chain D+: solvent (overflows at 9999 residues per chain)

Using fixed letters ensures downstream code (``SystemComponentInfo``,
``AtomGroupResolver``, ``from_topology()``) always sees the expected chain
IDs — absent components would otherwise shift later chain letters and cause
restraints to target wrong atoms.
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from openff.toolkit import Topology

LOGGER = logging.getLogger(__name__)

CHAIN_LETTERS = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
PROTEIN_CHAIN = "A"
SUBSTRATE_CHAIN = "B"
POLYMER_CHAIN = "C"
SOLVENT_START_IDX = 3  # index of 'D' in CHAIN_LETTERS
MAX_RESIDUE_PER_CHAIN = 9999


class PDBIdentifierAssigner:
    """Assign PDB-compliant chain IDs and residue numbers to a topology.

    Parameters
    ----------
    n_enzyme_molecules : int
        Number of protein/enzyme molecules (assigned chain A).
    n_substrate_molecules : int
        Number of substrate molecules (assigned chain B).
    n_polymer_chains : int
        Number of polymer chains (assigned chain C).
    """

    def __init__(
        self,
        n_enzyme_molecules: int,
        n_substrate_molecules: int,
        n_polymer_chains: int,
    ) -> None:
        self._n_enzyme_molecules = n_enzyme_molecules
        self._n_substrate_molecules = n_substrate_molecules
        self._n_polymer_chains = n_polymer_chains

    def assign(self, topology: Topology) -> None:
        """Assign chain IDs and residue numbers to a solvated topology in place.

        This method assigns chain IDs and residue numbers based on the molecule
        counts provided at construction. Every atom becomes uniquely identifiable
        by the tuple ``(chain_id, residue_number, residue_name, atom_name)``
        for downstream analysis tools like MDAnalysis and PyMOL.

        Parameters
        ----------
        topology : Topology
            OpenFF topology (typically a solvated topology) to modify in place.
        """
        mol_idx = 0

        # 1. Protein: always chain A, preserve original residue numbers.
        if self._n_enzyme_molecules > 0:
            LOGGER.debug(f"Assigning chain {PROTEIN_CHAIN} to protein")

            for _ in range(self._n_enzyme_molecules):
                mol = topology.molecule(mol_idx)
                for atom in mol.atoms:
                    atom.metadata["chain_id"] = PROTEIN_CHAIN
                    # Ensure residue_number is a string (PDB loader may store
                    # as int; OpenMM's addResidue(id=...) expects a string).
                    if "residue_number" in atom.metadata:
                        atom.metadata["residue_number"] = str(atom.metadata["residue_number"])
                mol_idx += 1

        # 2. Substrate: always chain B, residue 1.
        if self._n_substrate_molecules > 0:
            LOGGER.debug(f"Assigning chain {SUBSTRATE_CHAIN} to substrate")

            for _ in range(self._n_substrate_molecules):
                mol = topology.molecule(mol_idx)
                for atom in mol.atoms:
                    atom.metadata["chain_id"] = SUBSTRATE_CHAIN
                    atom.metadata["residue_number"] = "1"
                mol_idx += 1

        # 3. Polymers: always chain C, continue residue numbering across chains.
        if self._n_polymer_chains > 0:
            LOGGER.debug(
                f"Assigning chain {POLYMER_CHAIN} to {self._n_polymer_chains} polymer chain(s)"
            )

            # Track residue number across all polymer chains (continue, don't restart)
            polymer_residue_num = 1

            for _ in range(self._n_polymer_chains):
                mol = topology.molecule(mol_idx)

                # Group atoms by their current residue_number to identify
                # monomers. Polymer molecules have per-monomer residue
                # metadata from SDF.
                current_monomer_residue = None

                for atom in mol.atoms:
                    atom.metadata["chain_id"] = POLYMER_CHAIN

                    # Check if this atom belongs to a new monomer
                    atom_residue = atom.metadata.get("residue_number", "0")
                    if atom_residue != current_monomer_residue:
                        # New monomer - increment our counter
                        if current_monomer_residue is not None:
                            polymer_residue_num += 1
                        current_monomer_residue = atom_residue

                    # Assign the sequential residue number
                    atom.metadata["residue_number"] = str(polymer_residue_num)

                # After processing this polymer chain, increment for next
                # chain's first monomer.
                polymer_residue_num += 1
                mol_idx += 1

        # 4. Solvent: always starts at chain D (index 3).
        self._assign_solvent_identifiers(
            topology=topology,
            start_mol_idx=mol_idx,
            start_chain_idx=SOLVENT_START_IDX,
        )

        LOGGER.info(
            f"PDB identifiers assigned: protein={self._n_enzyme_molecules}, "
            f"substrate={self._n_substrate_molecules}, polymers={self._n_polymer_chains}, "
            f"solvent molecules start at chain {CHAIN_LETTERS[SOLVENT_START_IDX]}"
        )

    def _assign_solvent_identifiers(
        self,
        topology: Topology,
        start_mol_idx: int,
        start_chain_idx: int,
        chain_letters: str = CHAIN_LETTERS,
        max_residue: int = MAX_RESIDUE_PER_CHAIN,
    ) -> None:
        """Assign chain IDs and residue numbers to solvent molecules.

        Solvent molecules (water, ions, co-solvents) are numbered sequentially.
        When a residue number exceeds ``max_residue`` (9999), the chain letter
        advances and the residue counter restarts at 1.

        Parameters
        ----------
        topology : Topology
            Topology to modify in place.
        start_mol_idx : int
            Index of first solvent molecule in topology.
        start_chain_idx : int
            Index into ``chain_letters`` for the first solvent chain.
        chain_letters : str, optional
            Available chain ID characters, by default ``"ABCDE...Z"``.
        max_residue : int, optional
            Maximum residue number before overflow, by default 9999.
        """
        chain_idx = start_chain_idx
        residue_num = 1

        n_solvent = topology.n_molecules - start_mol_idx
        LOGGER.debug(f"Assigning identifiers to {n_solvent} solvent molecules")

        for mol_idx in range(start_mol_idx, topology.n_molecules):
            # Check for overflow before processing this molecule
            if residue_num > max_residue:
                chain_idx += 1
                residue_num = 1

                if chain_idx >= len(chain_letters):
                    LOGGER.warning(
                        f"Exceeded {len(chain_letters)} chain letters - cycling. "
                        "Consider using a topology format with larger chain ID capacity."
                    )
                    chain_idx = chain_idx % len(chain_letters)

            chain_id = chain_letters[chain_idx]
            mol = topology.molecule(mol_idx)

            for atom in mol.atoms:
                atom.metadata["chain_id"] = chain_id
                atom.metadata["residue_number"] = str(residue_num)

            residue_num += 1

        # Log summary
        n_chains_used = chain_idx - start_chain_idx + 1
        if n_chains_used > 1:
            LOGGER.info(
                f"Solvent required {n_chains_used} chains "
                f"({chain_letters[start_chain_idx]}-{chain_letters[chain_idx]})"
            )


def renumber_chains_sequentially(topology: Topology) -> None:
    """Assign sequential 1-indexed chain IDs to each molecule in the topology.

    Legacy helper, kept for callers that want the old per-molecule numbering
    (``chain_id = "1"``, ``"2"``, ...). New code should prefer
    :class:`PDBIdentifierAssigner` for PDB-compliant A/B/C/D+ chain layout.

    Parameters
    ----------
    topology : Topology
        Topology to modify in place.
    """
    for i, mol in enumerate(topology.molecules):
        for atom in mol.atoms:
            atom.metadata["chain_id"] = str(i + 1)


def fix_zero_indexed_residues(topology: Topology) -> None:
    """Increment any 0-indexed residue numbers for GROMACS compatibility.

    GROMACS requires residue numbers to be 1-indexed. This function checks
    all atoms in the topology and increments any 0-indexed residue numbers
    in place. Both string and integer representations are handled.

    Parameters
    ----------
    topology : Topology
        Topology to modify in place.
    """
    found_zero_indexed = False

    # First pass: check for 0-indexed residues
    for molecule in topology.molecules:
        for atom in molecule.atoms:
            residue_num = atom.metadata.get("residue_number")
            if residue_num is not None:
                # Handle both string and int representations
                if isinstance(residue_num, str):
                    try:
                        if int(residue_num) == 0:
                            found_zero_indexed = True
                            break
                    except ValueError:
                        pass
                elif residue_num == 0:
                    found_zero_indexed = True
                    break
        if found_zero_indexed:
            break

    if not found_zero_indexed:
        LOGGER.debug("No 0-indexed residues found")
        return

    # Second pass: fix 0-indexed residues
    LOGGER.info("Fixing 0-indexed residues for GROMACS compatibility")
    for molecule in topology.molecules:
        for atom in molecule.atoms:
            residue_num = atom.metadata.get("residue_number")
            if residue_num is not None:
                if isinstance(residue_num, str):
                    try:
                        atom.metadata["residue_number"] = str(int(residue_num) + 1)
                    except ValueError:
                        pass
                else:
                    atom.metadata["residue_number"] = residue_num + 1

    LOGGER.info("Fixed all 0-indexed residues")
