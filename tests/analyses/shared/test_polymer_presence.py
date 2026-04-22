"""Tests for shared polymer-presence helpers."""

from __future__ import annotations

import types
from pathlib import Path
from types import SimpleNamespace

import pytest

from polyzymd.analyses.shared.polymer_presence import has_polymer_atoms, has_polymer_configured


def _make_condition(tmp_path: Path) -> SimpleNamespace:
    sim_config = SimpleNamespace(
        output=SimpleNamespace(projects_directory=tmp_path),
        get_working_directory=lambda replicate: tmp_path / f"run_{replicate}",
    )
    return SimpleNamespace(sim_config=sim_config, replicates=(1, 2))


def test_has_polymer_configured_respects_missing_and_disabled() -> None:
    """Configuration helper should reject missing or disabled polymer blocks."""
    condition_none = SimpleNamespace(sim_config=SimpleNamespace(polymers=None))
    condition_disabled = SimpleNamespace(
        sim_config=SimpleNamespace(polymers=SimpleNamespace(enabled=False))
    )
    condition_enabled = SimpleNamespace(
        sim_config=SimpleNamespace(polymers=SimpleNamespace(enabled=True))
    )

    assert has_polymer_configured(condition_none) is False
    assert has_polymer_configured(condition_disabled) is False
    assert has_polymer_configured(condition_enabled) is True


def test_has_polymer_atoms_uses_cache_hits_before_topology(tmp_path: Path) -> None:
    """Cache discovery should short-circuit polymer presence checks."""
    condition = _make_condition(tmp_path)
    cache_dir = tmp_path / "analysis" / "contacts" / "run_1"
    cache_dir.mkdir(parents=True)
    (cache_dir / "result.json").write_text("{}", encoding="utf-8")

    found = has_polymer_atoms(
        condition,
        polymer_selection="chainid C",
        cached_result_globs=("analysis/contacts/run_1:*.json",),
    )

    assert found is True


def test_has_polymer_atoms_topology_fallback_detects_atoms(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Topology fallback should report polymer atoms when selection is non-empty."""
    condition = _make_condition(tmp_path)

    class _FakeUniverse:
        def __init__(self, _path: str) -> None:
            pass

        @staticmethod
        def select_atoms(_selection: str) -> list[int]:
            return [1, 2]

    fake_mda = types.SimpleNamespace(Universe=_FakeUniverse)

    class _FakeLoader:
        def __init__(self, _config) -> None:
            pass

        @staticmethod
        def find_topology(_run_dir: Path) -> Path:
            return Path("/tmp/topology.pdb")

    monkeypatch.setitem(__import__("sys").modules, "MDAnalysis", fake_mda)
    import polyzymd.analyses.shared.loader as loader_module

    monkeypatch.setattr(loader_module, "TrajectoryLoader", _FakeLoader)

    found = has_polymer_atoms(condition, polymer_selection="chainid C")
    assert found is True


def test_has_polymer_atoms_runtime_errors_respect_raise_flag(tmp_path: Path) -> None:
    """Runtime errors should be suppressible or raise based on caller choice."""
    condition = _make_condition(tmp_path)
    condition.sim_config.get_working_directory = lambda _replicate: (_ for _ in ()).throw(
        OSError("boom")
    )

    assert has_polymer_atoms(condition, polymer_selection="chainid C") is False

    with pytest.raises(OSError, match="boom"):
        has_polymer_atoms(
            condition,
            polymer_selection="chainid C",
            raise_on_runtime_error=True,
        )
