"""Autocorrelation baseline snapshots for the pymbar migration (B1).

These tests pin the numeric outputs of
``polyzymd.analyses.shared.autocorrelation.statistical_inefficiency`` and
``estimate_correlation_time`` against deterministic synthetic AR(1)
processes. The stored golden values are the **pre-pymbar baseline**.

When B1 swaps the implementation to ``pymbar.timeseries``, these tests
will fail. Review the deltas:

- If agreement is within expected floating-point noise, update the
  goldens with ``POLYZYMD_UPDATE_GOLDEN=1`` and commit with a message
  like ``test(regression): refresh autocorrelation goldens for pymbar``.
- If the numerical drift is large (>1% relative or >0.1 absolute on g),
  that is a scientific issue to investigate before accepting the
  migration.

The AR(1) process ``x_{t+1} = phi * x_t + eps_t`` has a true correlation
time ``tau = -1 / ln(phi)`` (in frame units) and a true statistical
inefficiency ``g = (1 + phi) / (1 - phi)`` (Chodera et al. 2007).
"""

from __future__ import annotations

from typing import Any

import numpy as np
import pytest

from polyzymd.analyses.shared.autocorrelation import (
    estimate_correlation_time,
    statistical_inefficiency,
)

from .conftest import assert_matches_golden


def _ar1_series(phi: float, n: int, seed: int) -> np.ndarray:
    """Generate an AR(1) series ``x_{t+1} = phi * x_t + eps_t`` with unit-variance noise.

    Uses a fixed RandomState so results are deterministic across platforms.
    """
    rng = np.random.RandomState(seed)
    noise = rng.normal(loc=0.0, scale=1.0, size=n)
    x = np.empty(n, dtype=np.float64)
    x[0] = noise[0]
    for t in range(1, n):
        x[t] = phi * x[t - 1] + noise[t]
    return x


# phi values chosen to span realistic MD correlation regimes:
#   phi=0.0 -> g=1.0   (uncorrelated, e.g. well-converged scalar)
#   phi=0.5 -> g=3.0   (mild correlation)
#   phi=0.9 -> g=19.0  (strongly correlated, e.g. RMSD)
#   phi=0.98 -> g=99.0 (near-pathological, e.g. slow conformational drift)
AR1_CASES = [
    ("uncorrelated", 0.0, 2000, 20260416),
    ("mild", 0.5, 2000, 20260416),
    ("strong", 0.9, 5000, 20260416),
    ("near_pathological", 0.98, 10000, 20260416),
]


@pytest.mark.parametrize("label,phi,n,seed", AR1_CASES, ids=[c[0] for c in AR1_CASES])
def test_statistical_inefficiency_baseline(label: str, phi: float, n: int, seed: int) -> None:
    """Pin g = statistical_inefficiency(x) for synthetic AR(1) series.

    Snapshots both the FFT path (``fft=True``, production default) and the
    direct path (``fft=False``) so the migration can be evaluated on both.
    """
    x = _ar1_series(phi=phi, n=n, seed=seed)

    g_fft = statistical_inefficiency(x, mintime=3, fft=True)
    g_direct = statistical_inefficiency(x, mintime=3, fft=False)

    # True g for reference only (not snapshotted; we snapshot *current* output,
    # not ground truth, so the test detects implementation drift).
    true_g = (1.0 + phi) / (1.0 - phi) if phi < 1.0 else float("inf")

    payload: dict[str, Any] = {
        "case": label,
        "phi": phi,
        "n_samples": n,
        "seed": seed,
        "true_g_reference_only": true_g,
        "g_fft": float(g_fft),
        "g_direct": float(g_direct),
        "n_eff_fft": n / float(g_fft),
    }

    assert_matches_golden(f"statistical_inefficiency_{label}", payload)


@pytest.mark.parametrize("label,phi,n,seed", AR1_CASES, ids=[c[0] for c in AR1_CASES])
@pytest.mark.parametrize("method", ["first_zero", "exponential_fit", "integration"])
def test_estimate_correlation_time_baseline(
    label: str, phi: float, n: int, seed: int, method: str
) -> None:
    """Pin tau, g, and n_independent from estimate_correlation_time() on AR(1).

    The ``integration`` method is production default. The other two are
    snapshotted to detect unintended regressions in the alternative paths.
    """
    x = _ar1_series(phi=phi, n=n, seed=seed)

    result = estimate_correlation_time(
        x,
        timestep=1.0,
        timestep_unit="frames",
        method=method,  # type: ignore[arg-type]
    )

    payload: dict[str, Any] = {
        "case": label,
        "phi": phi,
        "n_samples": n,
        "seed": seed,
        "method": method,
        "tau": float(result.tau),
        "tau_unit": result.tau_unit,
        "statistical_inefficiency": float(result.statistical_inefficiency),
        "n_independent": int(result.n_independent),
        "warning": result.warning,
    }

    assert_matches_golden(f"estimate_correlation_time_{label}_{method}", payload)
