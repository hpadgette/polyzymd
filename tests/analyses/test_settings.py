"""Tests for ``polyzymd.analyses.base._settings``.

Covers :class:`BaseAnalysisSettings` and :class:`BaseRunSettings`:

- Default values
- Field-level validation (``alpha`` bounds, ``label`` non-empty)
- ``extra="forbid"`` rejects unknown YAML keys
- Subclassing works for downstream plugins (adds fields, keeps validators)
"""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from polyzymd.analyses.base._settings import (
    BaseAnalysisSettings,
    BaseRunSettings,
)

# ---------------------------------------------------------------------------
# BaseAnalysisSettings
# ---------------------------------------------------------------------------


class TestBaseAnalysisSettingsDefaults:
    def test_instantiation_with_defaults(self):
        s = BaseAnalysisSettings()
        assert s.selection == "protein"
        assert s.equilibration == "auto"
        assert s.alpha == 0.05

    def test_custom_values_accepted(self):
        s = BaseAnalysisSettings(
            selection="protein and chainid A",
            equilibration="10ns",
            alpha=0.01,
        )
        assert s.selection == "protein and chainid A"
        assert s.equilibration == "10ns"
        assert s.alpha == 0.01

    def test_equilibration_auto_literal_accepted(self):
        # The "auto" literal is accepted as Literal["auto"]
        s = BaseAnalysisSettings(equilibration="auto")
        assert s.equilibration == "auto"

    def test_equilibration_numeric_string_accepted(self):
        # Arbitrary str values are accepted (resolved at compute time)
        s = BaseAnalysisSettings(equilibration="50000")
        assert s.equilibration == "50000"


class TestBaseAnalysisSettingsValidation:
    @pytest.mark.parametrize("bad_alpha", [0.0, 1.0, -0.1, 1.5])
    def test_alpha_out_of_bounds(self, bad_alpha):
        with pytest.raises(ValidationError):
            BaseAnalysisSettings(alpha=bad_alpha)

    @pytest.mark.parametrize("good_alpha", [0.001, 0.05, 0.1, 0.999])
    def test_alpha_in_bounds(self, good_alpha):
        s = BaseAnalysisSettings(alpha=good_alpha)
        assert s.alpha == good_alpha

    def test_extra_field_forbidden(self):
        with pytest.raises(ValidationError) as exc_info:
            BaseAnalysisSettings(unknown_field="oops")  # type: ignore[call-arg]
        assert "unknown_field" in str(exc_info.value)


class TestBaseAnalysisSettingsSubclassing:
    def test_subclass_can_add_fields(self):
        class MySettings(BaseAnalysisSettings):
            cutoff: float = 4.5

        s = MySettings(cutoff=3.0)
        assert s.cutoff == 3.0
        assert s.selection == "protein"  # inherited default
        assert s.alpha == 0.05  # inherited default

    def test_subclass_inherits_extra_forbid(self):
        class MySettings(BaseAnalysisSettings):
            cutoff: float = 4.5

        with pytest.raises(ValidationError):
            MySettings(unknown_field="oops")  # type: ignore[call-arg]

    def test_subclass_inherits_alpha_bounds(self):
        class MySettings(BaseAnalysisSettings):
            cutoff: float = 4.5

        with pytest.raises(ValidationError):
            MySettings(alpha=-0.1)


# ---------------------------------------------------------------------------
# BaseRunSettings
# ---------------------------------------------------------------------------


class TestBaseRunSettingsDefaults:
    def test_requires_label(self):
        with pytest.raises(ValidationError):
            BaseRunSettings()  # type: ignore[call-arg]

    def test_label_non_empty(self):
        with pytest.raises(ValidationError):
            BaseRunSettings(label="")

    def test_minimal_instantiation(self):
        r = BaseRunSettings(label="default")
        assert r.label == "default"
        assert r.selection == "protein"  # default

    def test_custom_selection(self):
        r = BaseRunSettings(label="ca", selection="name CA")
        assert r.label == "ca"
        assert r.selection == "name CA"


class TestBaseRunSettingsValidation:
    def test_extra_field_forbidden(self):
        with pytest.raises(ValidationError) as exc_info:
            BaseRunSettings(label="x", unknown="oops")  # type: ignore[call-arg]
        assert "unknown" in str(exc_info.value)


class TestBaseRunSettingsSubclassing:
    def test_subclass_can_add_fields(self):
        class RMSDRunSettings(BaseRunSettings):
            reference_frame: int = 0

        r = RMSDRunSettings(label="ca", selection="name CA", reference_frame=100)
        assert r.label == "ca"
        assert r.selection == "name CA"
        assert r.reference_frame == 100

    def test_subclass_inherits_label_requirement(self):
        class RMSDRunSettings(BaseRunSettings):
            reference_frame: int = 0

        with pytest.raises(ValidationError):
            RMSDRunSettings(reference_frame=100)  # type: ignore[call-arg]

    def test_subclass_inherits_extra_forbid(self):
        class RMSDRunSettings(BaseRunSettings):
            reference_frame: int = 0

        with pytest.raises(ValidationError):
            RMSDRunSettings(label="x", unknown_field="oops")  # type: ignore[call-arg]
