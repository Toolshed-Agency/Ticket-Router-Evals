"""Comparing two runs: each overall metric's change and the tickets whose pass flipped (plan
Task 8)."""

from typing import Any

import pytest

from harness.compare import compare
from harness.results import ResultsFile
from tests.test_results import aggregate, results, ticket, with_provenance


def run(run_id: str, tickets: list[dict[str, Any]], rows: list[dict[str, Any]]) -> ResultsFile:
    return ResultsFile.model_validate(results(run_id=run_id, tickets=tickets, aggregates=rows))


A = run(
    "a-run",
    [ticket(ticket_id="LDG-0001"), ticket(ticket_id="LDG-0002"), ticket(ticket_id="LDG-0003")],
    [
        aggregate(metric="pass_rate", value=0.5, n=4, ci_low=0.1, ci_high=0.9),
        aggregate(metric="p1_recall", value=1.0, n=2, ci_low=0.2, ci_high=1.0),
        aggregate(metric="pass_rate", group="slice:pii", value=1.0, n=1, ci_low=0.0, ci_high=1.0),
        aggregate(metric="latency_p50_ms", value=1500.0, n=4, ci_low=None, ci_high=None),
    ],
)
B = run(
    "b-run",
    [
        ticket(ticket_id="LDG-0001"),
        ticket(ticket_id="LDG-0002", passed=False),
        ticket(ticket_id="LDG-0003"),
    ],
    [
        aggregate(metric="pass_rate", value=0.75, n=4, ci_low=0.2, ci_high=0.95),
        aggregate(metric="schema_validity", value=1.0, n=4, ci_low=0.4, ci_high=1.0),
        aggregate(metric="latency_p50_ms", value=1250.0, n=4, ci_low=None, ci_high=None),
    ],
)


def test_compare_shows_each_overall_metric_and_its_change() -> None:
    table = compare(A, B)
    lines = table.splitlines()
    assert "| metric | a-run | b-run | change |" in lines
    assert "| latency_p50_ms | 1500.000 | 1250.000 | -250.000 |" in lines
    assert "| p1_recall | 1.000 | n/a | n/a |" in lines
    assert "| pass_rate | 0.500 | 0.750 | +0.250 |" in lines
    assert "| schema_validity | n/a | 1.000 | n/a |" in lines
    assert not any("slice:pii" in line for line in lines)  # overall only
    rows = [line.split(" | ")[0] for line in lines if line.startswith("| ") and "---" not in line]
    assert rows == [
        "| metric",
        "| latency_p50_ms",
        "| p1_recall",
        "| pass_rate",
        "| schema_validity",
    ]


def test_compare_lists_the_tickets_whose_pass_flipped() -> None:
    lines = compare(A, B).splitlines()
    assert "- LDG-0002: pass -> fail" in lines
    assert not any("LDG-0001" in line for line in lines)
    assert not any("LDG-0003" in line for line in lines)


def test_compare_says_when_no_ticket_flipped() -> None:
    assert "No ticket's pass changed." in compare(A, A).splitlines()


def test_compare_shows_a_metric_without_a_value() -> None:
    empty = run(
        "c-run",
        [ticket(ticket_id="LDG-0001")],
        [aggregate(metric="cost_per_1000_usd", value=None, n=1, ci_low=None, ci_high=None)],
    )
    assert "| cost_per_1000_usd | n/a | n/a | n/a |" in compare(empty, empty).splitlines()


def test_compare_refuses_different_splits() -> None:
    other = ResultsFile.model_validate(with_provenance(split="test", fewshot_sha256=None))
    with pytest.raises(ValueError, match="split"):
        compare(A, other)


def test_compare_refuses_different_datasets() -> None:
    other = ResultsFile.model_validate(with_provenance(dataset_sha256="0" * 64))
    with pytest.raises(ValueError, match="dataset"):
        compare(A, other)


def test_compare_refuses_different_tickets() -> None:
    # Session F review: the same split and file can still score different tickets (another
    # few-shot list, or a hand-edited results file); a ticket missing from one side is reported.
    fewer = run("c-run", [ticket(ticket_id="LDG-0001"), ticket(ticket_id="LDG-0004")], [])
    with pytest.raises(ValueError, match=r"LDG-0002, LDG-0003.*LDG-0004"):
        compare(A, fewer)
