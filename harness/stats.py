"""Exact intervals and percentiles for the metrics (spec section 8; plan P4-D9).

Standard library only: a Clopper-Pearson interval by bisection on the binomial tails, and a
percentile by linear interpolation between the closest ranks (numpy's default, and
`statistics.quantiles(method="inclusive")`), so a reader can recompute every published number.
"""

import math
from collections.abc import Callable, Sequence


def _whole(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _cdf(log_choose: Sequence[float], k: int, p: float) -> float:
    """P(X <= k) for X ~ Binomial(n, p), with 0 < p < 1; `log_choose[i]` is log C(n, i)."""
    n = len(log_choose) - 1
    log_p, log_q = math.log(p), math.log1p(-p)
    return math.fsum(math.exp(log_choose[i] + i * log_p + (n - i) * log_q) for i in range(k + 1))


def _bisect(rising: Callable[[float], float], target: float) -> float:
    """The p in (0, 1) where an increasing function of p reaches the target."""
    low, high = 0.0, 1.0
    # Halve until the two ends are adjacent floats: always ends, and as exact as a float can be.
    while (middle := (low + high) / 2) not in (low, high):
        if rising(middle) < target:
            low = middle
        else:
            high = middle
    return middle


def clopper_pearson(k: int, n: int, confidence: float = 0.95) -> tuple[float, float]:
    """The exact two-sided interval for k successes in n trials."""
    if not _whole(n) or n < 1:
        raise ValueError(f"n must be a whole number, at least 1; got {n!r}")
    if not _whole(k) or not 0 <= k <= n:
        raise ValueError(f"k must be a whole number from 0 to n; got {k!r}")
    if not 0 < confidence < 1:
        raise ValueError(f"confidence must be between 0 and 1; got {confidence!r}")
    tail = (1 - confidence) / 2
    log_n = math.lgamma(n + 1)
    log_choose = [log_n - math.lgamma(i + 1) - math.lgamma(n - i + 1) for i in range(n + 1)]
    # Low end: P(X >= k) = tail, which rises with p. High end: P(X <= k) = tail, which falls.
    low = 0.0 if k == 0 else _bisect(lambda p: 1 - _cdf(log_choose, k - 1, p), tail)
    high = 1.0 if k == n else _bisect(lambda p: -_cdf(log_choose, k, p), -tail)
    return low, high


def percentile(values: Sequence[float], q: float) -> float:
    """The q-th quantile (q from 0 to 1) by linear interpolation between the closest ranks."""
    if not values:
        raise ValueError("no values to take a percentile of")
    if not 0 <= q <= 1:
        raise ValueError(f"q must be between 0 and 1; got {q!r}")
    ordered = sorted(values)
    position = (len(ordered) - 1) * q
    below = math.floor(position)
    above = min(below + 1, len(ordered) - 1)
    return ordered[below] + (ordered[above] - ordered[below]) * (position - below)
