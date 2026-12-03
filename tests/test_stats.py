"""Exact intervals and percentiles (plan P4-D9). Reference values: the plan's Environment facts,
computed by bisection on the binomial tails and matching R's `binom.test`."""

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from harness.stats import clopper_pearson, percentile

REFERENCE = [
    (5, 5, 0.478176, 1.0),
    (0, 5, 0.0, 0.521824),
    (1, 10, 0.002529, 0.445016),
    (7, 10, 0.347547, 0.933260),
    (130, 142, 0.857036, 0.955570),
    (0, 1, 0.0, 0.975),
]


@pytest.mark.parametrize(("k", "n", "low", "high"), REFERENCE)
def test_reference_intervals(k: int, n: int, low: float, high: float) -> None:
    got_low, got_high = clopper_pearson(k, n)
    assert got_low == pytest.approx(low, abs=1e-6)
    assert got_high == pytest.approx(high, abs=1e-6)


def test_edges_are_exact() -> None:
    assert clopper_pearson(0, 7)[0] == 0.0
    assert clopper_pearson(7, 7)[1] == 1.0


def test_other_confidence() -> None:
    # 0/1 at 90%: the upper end solves (1 - p) = 0.05.
    assert clopper_pearson(0, 1, confidence=0.9)[1] == pytest.approx(0.95, abs=1e-6)


@pytest.mark.parametrize(
    ("k", "n", "confidence", "message"),
    [
        (0, 0, 0.95, "n must"),
        (6, 5, 0.95, "k must"),
        (-1, 5, 0.95, "k must"),
        (True, 5, 0.95, "k must"),
        (1, True, 0.95, "n must"),
        (1, 5, 0.0, "confidence must"),
        (1, 5, 1.0, "confidence must"),
        (1, 5, 1.5, "confidence must"),
    ],
)
def test_refuses(k: int, n: int, confidence: float, message: str) -> None:
    with pytest.raises(ValueError, match=message):
        clopper_pearson(k, n, confidence)


def test_percentile() -> None:
    assert percentile([1, 2, 3, 4], 0.5) == pytest.approx(2.5)
    assert percentile([1, 2, 3, 4], 0.95) == pytest.approx(3.85)
    hundreds = [100.0 * i for i in range(1, 11)]
    assert percentile(hundreds, 0.5) == pytest.approx(550)
    assert percentile(hundreds, 0.95) == pytest.approx(955)
    assert percentile(list(reversed(hundreds)), 0.95) == pytest.approx(955)
    for q in (0.0, 0.5, 0.95, 1.0):
        assert percentile([7], q) == 7


def test_percentile_refuses() -> None:
    with pytest.raises(ValueError, match="no values"):
        percentile([], 0.5)
    for q in (-0.1, 1.1):
        with pytest.raises(ValueError, match="q must"):
            percentile([1, 2], q)


counts = st.integers(min_value=1, max_value=300).flatmap(
    lambda n: st.tuples(st.integers(min_value=0, max_value=n), st.just(n))
)


# Each example sums up to 600 binomial terms per bisection step; coverage tracing slows it.
@settings(deadline=None)
@given(counts)
def test_interval_contains_the_proportion(kn: tuple[int, int]) -> None:
    k, n = kn
    low, high = clopper_pearson(k, n)
    assert 0.0 <= low <= k / n <= high <= 1.0


# Each example sums up to 600 binomial terms per bisection step; coverage tracing slows it.
@settings(deadline=None)
@given(counts)
def test_interval_narrows_with_more_data(kn: tuple[int, int]) -> None:
    k, n = kn
    low, high = clopper_pearson(k, n)
    low2, high2 = clopper_pearson(2 * k, 2 * n)
    assert high2 - low2 < high - low
