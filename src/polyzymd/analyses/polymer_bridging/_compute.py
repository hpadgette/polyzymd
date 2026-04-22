"""Compute and statistics helpers for polymer-bridging analysis."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from typing import Any, Sequence

import numpy as np

from polyzymd.analyses.base import Condition
from polyzymd.analyses.shared.groupings import ProteinAAClassification

ResiduePairDistances = dict[tuple[int, int], float]


@dataclass(frozen=True)
class PolymerBridgingObservation:
    """One fragment-frame observation with chemistry metadata.

    Attributes
    ----------
    protein_residues : set[int]
        Residue IDs of all protein residues contacted by this fragment.
    protein_resnames : dict[int, str]
        Mapping from protein residue ID to residue name.
    protein_groups : dict[int, str]
        Mapping from protein residue ID to amino acid class.
    contacting_polymer_resids : set[int]
        Residue IDs of polymer monomers that participate in contacts.
    polymer_resnames : dict[int, str]
        Mapping from polymer residue ID to monomer name.
    fragment_signature : tuple[str, ...]
        Ordered sequence of monomer names in the fragment.
    ca_distances : ResiduePairDistances
        Frame-wise C-alpha distances for contacted residue pairs.
    pair_min_distances : dict[tuple[int, int], float]
        Minimum atom-level distance for each (polymer_resid, protein_resid) pair.
    """

    protein_residues: set[int]
    protein_resnames: dict[int, str]
    protein_groups: dict[int, str]
    contacting_polymer_resids: set[int]
    polymer_resnames: dict[int, str]
    fragment_signature: tuple[str, ...]
    ca_distances: ResiduePairDistances
    pair_min_distances: dict[tuple[int, int], float]


FrameContactObservation = PolymerBridgingObservation | tuple[set[int], ResiduePairDistances]


def _compute_bridging_statistics_from_frames(
    frame_contacts: Sequence[set[int] | FrameContactObservation],
    *,
    min_ca_distance_angstrom: float,
    ca_distances: ResiduePairDistances | None = None,
) -> dict[str, Any]:
    """Compute per-replicate oligomer bridging statistics from frame contacts."""
    eligible_counts: list[int] = []
    default_ca_distances = ca_distances or {}
    anchor_group_counter: Counter[str] = Counter()
    peripheral_group_counter: Counter[str] = Counter()
    multivalent_group_counter: Counter[str] = Counter()
    polymer_contact_counter: Counter[str] = Counter()
    polymer_anchor_counter: Counter[str] = Counter()
    anchor_to_peripheral_counter: Counter[tuple[str, str]] = Counter()
    polymer_anchor_to_protein_anchor_counter: Counter[tuple[str, str]] = Counter()
    fragment_signature_counter: Counter[str] = Counter()

    for observation in frame_contacts:
        if isinstance(observation, PolymerBridgingObservation):
            residues = observation.protein_residues
            observation_distances = observation.ca_distances
        elif isinstance(observation, tuple):
            residues, observation_distances = observation
        else:
            residues = observation
            observation_distances = default_ca_distances
        if not residues:
            continue

        eligible = _count_eligible_residues(
            residues,
            min_ca_distance_angstrom,
            observation_distances,
        )
        eligible_counts.append(eligible)

        if not isinstance(observation, PolymerBridgingObservation):
            continue

        eligible_residues = _eligible_residue_set(
            observation.protein_residues,
            min_ca_distance_angstrom,
            observation.ca_distances,
        )
        if len(eligible_residues) <= 1:
            continue

        fragment_signature_counter[_format_signature(observation.fragment_signature)] += 1
        anchor = _find_anchor_pair(observation, eligible_residues)
        anchor_protein_group = (
            observation.protein_groups.get(anchor[1], "unknown") if anchor else "unknown"
        )
        if anchor:
            polymer_anchor_counter[observation.polymer_resnames.get(anchor[0], "unknown")] += 1
            polymer_anchor_to_protein_anchor_counter[
                (observation.polymer_resnames.get(anchor[0], "unknown"), anchor_protein_group)
            ] += 1
        anchor_group_counter[anchor_protein_group] += 1

        for polymer_resid in observation.contacting_polymer_resids:
            polymer_contact_counter[observation.polymer_resnames.get(polymer_resid, "unknown")] += 1

        for resid in eligible_residues:
            group = observation.protein_groups.get(resid, "unknown")
            multivalent_group_counter[group] += 1
            if anchor and resid == anchor[1]:
                continue
            peripheral_group_counter[group] += 1
            anchor_to_peripheral_counter[(anchor_protein_group, group)] += 1

    if not eligible_counts:
        probs = {"1": 0.0, "2": 0.0, "3+": 0.0}
        return {
            "contacting_observations": 0,
            "multisite_observations": 0,
            "high_valency_observations": 0,
            "mean_contacts_per_contacting_oligomer": 0.0,
            "multisite_fraction": 0.0,
            "high_valency_fraction": 0.0,
            "valency_probabilities": probs,
            "anchor_protein_group_probabilities": {},
            "peripheral_protein_group_probabilities": {},
            "multivalent_protein_group_probabilities": {},
            "polymer_contact_type_probabilities": {},
            "polymer_anchor_type_probabilities": {},
            "anchor_to_peripheral_group_matrix": {},
            "polymer_anchor_to_protein_anchor_matrix": {},
            "fragment_signature_probabilities": {},
        }

    arr = np.array(eligible_counts, dtype=float)
    probs = {
        "1": float(np.mean(arr == 1)),
        "2": float(np.mean(arr == 2)),
        "3+": float(np.mean(arr >= 3)),
    }
    return {
        "contacting_observations": len(eligible_counts),
        "multisite_observations": int(np.sum(arr > 1)),
        "high_valency_observations": int(np.sum(arr >= 3)),
        "mean_contacts_per_contacting_oligomer": float(np.mean(arr)),
        "multisite_fraction": float(np.mean(arr > 1)),
        "high_valency_fraction": float(np.mean(arr >= 3)),
        "valency_probabilities": probs,
        "anchor_protein_group_probabilities": _normalize_counter(anchor_group_counter),
        "peripheral_protein_group_probabilities": _normalize_counter(peripheral_group_counter),
        "multivalent_protein_group_probabilities": _normalize_counter(multivalent_group_counter),
        "polymer_contact_type_probabilities": _normalize_counter(polymer_contact_counter),
        "polymer_anchor_type_probabilities": _normalize_counter(polymer_anchor_counter),
        "anchor_to_peripheral_group_matrix": _normalize_nested_counter(anchor_to_peripheral_counter),
        "polymer_anchor_to_protein_anchor_matrix": _normalize_nested_counter(
            polymer_anchor_to_protein_anchor_counter
        ),
        "fragment_signature_probabilities": _normalize_counter(fragment_signature_counter, top_n=10),
    }


def _count_eligible_residues(
    residues: set[int],
    min_ca_distance_angstrom: float,
    ca_distances: ResiduePairDistances,
) -> int:
    """Count residues that belong to at least one geometrically eligible pair."""
    if len(residues) <= 1 or min_ca_distance_angstrom <= 0:
        return len(residues)

    residues_sorted = sorted(residues)
    eligible: set[int] = set()
    for i, resid_i in enumerate(residues_sorted):
        for resid_j in residues_sorted[i + 1 :]:
            key = (min(resid_i, resid_j), max(resid_i, resid_j))
            if ca_distances.get(key, 0.0) >= min_ca_distance_angstrom:
                eligible.add(resid_i)
                eligible.add(resid_j)
    return len(eligible) if eligible else 1


def _eligible_residue_set(
    residues: set[int],
    min_ca_distance_angstrom: float,
    ca_distances: ResiduePairDistances,
) -> set[int]:
    """Return residues that belong to at least one eligible pair."""
    if len(residues) <= 1 or min_ca_distance_angstrom <= 0:
        return set(residues)

    residues_sorted = sorted(residues)
    eligible: set[int] = set()
    for i, resid_i in enumerate(residues_sorted):
        for resid_j in residues_sorted[i + 1 :]:
            key = (min(resid_i, resid_j), max(resid_i, resid_j))
            if ca_distances.get(key, 0.0) >= min_ca_distance_angstrom:
                eligible.add(resid_i)
                eligible.add(resid_j)
    return eligible or {min(residues_sorted)}


def _find_anchor_pair(
    observation: PolymerBridgingObservation,
    eligible_residues: set[int],
) -> tuple[int, int] | None:
    """Choose the closest polymer-protein residue pair within the eligible set."""
    best_pair: tuple[int, int] | None = None
    best_distance = float("inf")
    for pair, distance in observation.pair_min_distances.items():
        polymer_resid, protein_resid = pair
        if protein_resid not in eligible_residues:
            continue
        if distance < best_distance:
            best_distance = distance
            best_pair = pair
    return best_pair


def _normalize_counter(counter: Counter[str], top_n: int | None = None) -> dict[str, float]:
    """Convert counts to probabilities."""
    if not counter:
        return {}
    items = counter.most_common(top_n) if top_n is not None else sorted(counter.items())
    total = sum(count for _, count in items)
    if total <= 0:
        return {}
    return {key: float(count / total) for key, count in items}


def _normalize_nested_counter(counter: Counter[tuple[str, str]]) -> dict[str, dict[str, float]]:
    """Convert pair counts into row-normalized probabilities."""
    rows: dict[str, Counter[str]] = {}
    for (left, right), count in counter.items():
        rows.setdefault(left, Counter())[right] += count
    result: dict[str, dict[str, float]] = {}
    for left, row_counter in rows.items():
        total = sum(row_counter.values())
        result[left] = {
            right: float(count / total) for right, count in sorted(row_counter.items()) if total > 0
        }
    return result


def _format_signature(signature: Sequence[str]) -> str:
    return "-".join(signature)


def _collect_probability_series(results: Sequence[Any], attr: str) -> dict[str, list[float]]:
    """Collect one probability field into key-indexed replicate series."""
    keys = sorted({key for r in results for key in getattr(r, attr, {}).keys()})
    return {key: [float(getattr(r, attr, {}).get(key, 0.0)) for r in results] for key in keys}


def _series_mean(series: dict[str, list[float]]) -> dict[str, float]:
    """Compute mean for each probability series."""
    return {key: float(np.mean(vals)) for key, vals in series.items()}


def _series_sem(series: dict[str, list[float]]) -> dict[str, float]:
    """Compute SEM for each probability series."""
    return {key: _sem(vals) for key, vals in series.items()}


def _aggregate_nested_matrices(
    matrices: Sequence[dict[str, dict[str, float]]],
) -> tuple[dict[str, dict[str, float]], dict[str, dict[str, float]]]:
    """Aggregate nested row/column probability matrices across replicates."""
    rows = sorted({row for matrix in matrices for row in matrix})
    cols = sorted({col for matrix in matrices for row in matrix.values() for col in row})
    mean_result: dict[str, dict[str, float]] = {}
    sem_result: dict[str, dict[str, float]] = {}
    for row in rows:
        mean_result[row] = {}
        sem_result[row] = {}
        for col in cols:
            values = [float(matrix.get(row, {}).get(col, 0.0)) for matrix in matrices]
            mean_result[row][col] = float(np.mean(values))
            sem_result[row][col] = _sem(values)
    return mean_result, sem_result


def _sem(values: Sequence[float]) -> float:
    """Compute standard error of the mean with singleton protection."""
    arr = np.asarray(list(values), dtype=float)
    if arr.size <= 1:
        return 0.0
    return float(np.std(arr, ddof=1) / np.sqrt(arr.size))


def _compute_frame_contacts(
    condition: Condition,
    replicate: int,
    *,
    protein_selection: str,
    polymer_selection: str,
    cutoff: float,
    equilibration: str,
    min_ca_distance_angstrom: float = 0.0,
) -> tuple[list[FrameContactObservation], int, float]:
    """Compute per-fragment, per-frame contact observations from a trajectory."""
    from MDAnalysis.lib.distances import capped_distance

    from polyzymd.analyses.shared.loader import TrajectoryLoader, convert_time, parse_time_string

    loader = TrajectoryLoader(condition.sim_config)
    universe = loader.load_universe(replicate, cache=False)
    protein = universe.select_atoms(protein_selection)
    polymer = universe.select_atoms(polymer_selection)
    if len(protein) == 0 or len(polymer) == 0:
        return [], 0, 0.0

    protein_atom_to_resid = np.array([int(atom.resid) for atom in protein.atoms], dtype=np.int64)
    protein_atom_to_resname = np.array([str(atom.resname) for atom in protein.atoms], dtype=object)
    protein_grouping = ProteinAAClassification()
    ca_atom_index_by_resid: dict[int, int] = {}
    for residue in protein.residues:
        ca = residue.atoms.select_atoms("name CA")
        if len(ca) == 0:
            continue
        ca_atom_index_by_resid[int(residue.resid)] = int(ca.indices[0])
    if min_ca_distance_angstrom > 0.0 and not ca_atom_index_by_resid:
        raise ValueError(
            "No CA atoms were found in the selected protein topology while "
            "min_ca_distance_angstrom > 0; fix topology files to include CA labels"
        )

    eq_value, eq_unit = parse_time_string(equilibration)
    timestep_ps = loader.get_timestep(replicate, unit="ps")
    start_frame = int(convert_time(eq_value, eq_unit, "ps") / timestep_ps) if timestep_ps > 0 else 0

    observations: list[FrameContactObservation] = []
    fragments = list(polymer.fragments) if polymer.fragments else [polymer]
    for ts in universe.trajectory[start_frame:]:
        box = ts.dimensions
        all_positions = ts.positions
        for frag in fragments:
            pairs = capped_distance(
                frag.positions,
                protein.positions,
                max_cutoff=cutoff,
                box=box,
                return_distances=False,
            )
            if len(pairs) == 0:
                continue
            protein_atom_indices = np.asarray(pairs[:, 1], dtype=np.int64)
            polymer_atom_indices = np.asarray(pairs[:, 0], dtype=np.int64)
            residue_ids = {int(protein_atom_to_resid[idx]) for idx in protein_atom_indices}
            protein_resnames = {
                int(resid): str(resname)
                for resid, resname in zip(
                    protein_atom_to_resid[protein_atom_indices],
                    protein_atom_to_resname[protein_atom_indices],
                    strict=False,
                )
            }
            protein_groups = {
                resid: protein_grouping.classify(resname)
                for resid, resname in protein_resnames.items()
            }
            contacting_polymer_resids = {
                int(frag.atoms[int(local_idx)].resid) for local_idx in polymer_atom_indices
            }
            polymer_resnames = {int(res.resid): str(res.resname) for res in frag.residues}
            pair_min_distances = _compute_pair_min_distances(
                frag,
                protein,
                polymer_atom_indices,
                protein_atom_indices,
                protein_atom_to_resid,
            )
            observations.append(
                PolymerBridgingObservation(
                    protein_residues=residue_ids,
                    protein_resnames=protein_resnames,
                    protein_groups=protein_groups,
                    contacting_polymer_resids=contacting_polymer_resids,
                    polymer_resnames=polymer_resnames,
                    fragment_signature=tuple(str(res.resname) for res in frag.residues),
                    ca_distances=_observation_ca_distances(
                        residue_ids,
                        all_positions,
                        ca_atom_index_by_resid,
                    ),
                    pair_min_distances=pair_min_distances,
                )
            )
    return observations, max(len(universe.trajectory) - start_frame, 0), float(timestep_ps)


def _observation_ca_distances(
    residues: set[int],
    all_positions: np.ndarray,
    ca_atom_index_by_resid: dict[int, int],
) -> ResiduePairDistances:
    """Compute frame-wise CA distances for one contacted residue set."""
    distances: ResiduePairDistances = {}
    residues_sorted = sorted(residues)
    for i, resid_i in enumerate(residues_sorted):
        for resid_j in residues_sorted[i + 1 :]:
            key = (resid_i, resid_j)
            idx_i = ca_atom_index_by_resid.get(resid_i)
            idx_j = ca_atom_index_by_resid.get(resid_j)
            if idx_i is not None and idx_j is not None:
                pos_i = all_positions[idx_i]
                pos_j = all_positions[idx_j]
                distances[key] = float(np.linalg.norm(pos_i - pos_j))
    return distances


def _compute_pair_min_distances(
    frag: Any,
    protein: Any,
    polymer_atom_indices: np.ndarray,
    protein_atom_indices: np.ndarray,
    protein_atom_to_resid: np.ndarray,
) -> dict[tuple[int, int], float]:
    """Compute minimum atom distance for each polymer/protein residue pair."""
    distances: dict[tuple[int, int], float] = {}
    for local_poly_idx, protein_idx in zip(polymer_atom_indices, protein_atom_indices, strict=False):
        polymer_atom = frag.atoms[int(local_poly_idx)]
        polymer_resid = int(polymer_atom.resid)
        protein_resid = int(protein_atom_to_resid[int(protein_idx)])
        key = (polymer_resid, protein_resid)
        distance = float(
            np.linalg.norm(
                np.asarray(polymer_atom.position, dtype=float)
                - np.asarray(protein.atoms[int(protein_idx)].position, dtype=float)
            )
        )
        if key not in distances or distance < distances[key]:
            distances[key] = distance
    return distances
