"""Pure-Python statistics matching scripts/analyze_protocol_v2.py in the original project.

* sample SD uses ddof = 1;
* t intervals use the 0.975 quantile of Student's t (values below were computed with
  scipy.stats.t.ppf in the original project's environment, to 12 decimals);
* the exact paired sign-flip permutation test is two-sided, enumerates all 2^n sign
  patterns and counts |mean| >= |observed| - 1e-12, as in ``exact_sign_flip_p``;
* Holm adjustment follows ``holm`` (step-down, monotone, capped at 1).
"""

from __future__ import annotations

import itertools
import math
from collections.abc import Sequence

T_975 = {
    1: 12.706204736175, 2: 4.302652729749, 3: 3.182446305284, 4: 2.776445105198,
    5: 2.570581835636, 6: 2.446911851145, 7: 2.364624251593, 8: 2.306004135204,
    9: 2.262157162798, 10: 2.228138851986, 11: 2.200985160092, 12: 2.178812829667,
    13: 2.160368656463, 14: 2.144786687918, 15: 2.13144954556, 16: 2.119905299221,
    17: 2.109815577833, 18: 2.100922040241, 19: 2.093024054408, 20: 2.085963447266,
    21: 2.079613844728, 22: 2.073873067904, 23: 2.068657610419, 24: 2.063898561628,
    25: 2.059538552753, 26: 2.055529438643, 27: 2.05183051648, 28: 2.048407141795,
    29: 2.045229642133, 30: 2.042272456301, 31: 2.039513446396, 32: 2.03693334346,
    33: 2.034515297449, 34: 2.032244509318, 35: 2.03010792825, 36: 2.02809400098,
    37: 2.026192463029, 38: 2.024394163912, 39: 2.022690920037, 40: 2.021075390306,
}
MAX_EXACT_PERMUTATION_N = 16


def _finite(values: Sequence[float]) -> list[float]:
    out = [float(v) for v in values]
    if any(not math.isfinite(v) for v in out):
        raise ValueError("values must be finite")
    return out


def mean(values: Sequence[float]) -> float:
    vals = _finite(values)
    if not vals:
        raise ValueError("mean of empty sequence")
    return math.fsum(vals) / len(vals)


def sd(values: Sequence[float]) -> float | None:
    vals = _finite(values)
    if len(vals) < 2:
        return None
    mu = mean(vals)
    return math.sqrt(math.fsum((v - mu) ** 2 for v in vals) / (len(vals) - 1))


def t_interval(values: Sequence[float]) -> tuple[float, float] | None:
    vals = _finite(values)
    n = len(vals)
    if n < 2 or (n - 1) not in T_975:
        return None
    half = T_975[n - 1] * sd(vals) / math.sqrt(n)  # type: ignore[operator]
    mu = mean(vals)
    return (mu - half, mu + half)


def exact_sign_flip_p(diffs: Sequence[float]) -> float | None:
    vals = _finite(diffs)
    n = len(vals)
    if n == 0 or n > MAX_EXACT_PERMUTATION_N:
        return None
    observed = abs(mean(vals))
    count = 0
    for signs in itertools.product((1.0, -1.0), repeat=n):
        if abs(math.fsum(v * s for v, s in zip(vals, signs, strict=True)) / n) >= observed - 1e-12:
            count += 1
    return count / 2**n


def holm(pvalues: Sequence[float]) -> list[float]:
    m = len(pvalues)
    order = sorted(range(m), key=lambda i: pvalues[i])
    adjusted = [0.0] * m
    running = 0.0
    for rank, index in enumerate(order):
        running = max(running, (m - rank) * pvalues[index])
        adjusted[index] = min(1.0, running)
    return adjusted


def cohens_dz(diffs: Sequence[float]) -> float | None:
    s = sd(diffs)
    if s is None or s == 0:
        return None
    return mean(diffs) / s


def paired_summary(diffs_pp: Sequence[float]) -> dict:
    """Summary of paired differences already expressed in percentage points."""
    vals = _finite(diffs_pp)
    ci = t_interval(vals)
    return {
        "n": len(vals),
        "mean_diff_pp": mean(vals) if vals else None,
        "sd_diff_pp": sd(vals),
        "t_ci95_pp": list(ci) if ci else None,
        "cohens_dz": cohens_dz(vals),
        "n_positive": sum(v > 0 for v in vals),
        "n_zero": sum(v == 0 for v in vals),
        "p_exact_signflip": exact_sign_flip_p(vals) if len(vals) >= 2 else None,
    }


def describe(values: Sequence[float]) -> dict:
    vals = _finite(values)
    ci = t_interval(vals)
    return {
        "n": len(vals),
        "mean": mean(vals) if vals else None,
        "sd": sd(vals),
        "min": min(vals) if vals else None,
        "max": max(vals) if vals else None,
        "t_ci95": list(ci) if ci else None,
    }
