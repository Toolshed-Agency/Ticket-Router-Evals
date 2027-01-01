"""Every phase 4 metric on the hand-computed fixture (plan Task 3; spec section 8; P4-D8 to D10).

The expected values come from the plan's table, worked out by hand from the definitions.
"""

import pytest

from evals.judge import CRITERIA
from evals.metrics import aggregates
from harness.results import Aggregate, Repeat, TicketResult, Verdict
from harness.stats import clopper_pearson
from tests.fixtures.metrics_cases import CASES, RECORDS, RESULTS, Case, make_result, output_dict


def by_key(rows: list[Aggregate]) -> dict[tuple[str, str], Aggregate]:
    keys = [(row.metric, row.group) for row in rows]
    assert len(keys) == len(set(keys)), "each metric appears once per group"
    return {(row.metric, row.group): row for row in rows}


ROWS = by_key(aggregates(RECORDS, RESULTS))


def assert_proportion(metric: str, group: str, k: int, n: int) -> None:
    row = ROWS[(metric, group)]
    assert row.n == n, metric
    assert row.value == pytest.approx(k / n), metric
    assert (row.ci_low, row.ci_high) == clopper_pearson(k, n), metric


OVERALL = [
    ("pass_rate", 4, 10),
    ("team_accuracy", 8, 10),
    ("urgency_accuracy", 6, 10),
    ("urgency_within_one", 9, 10),
    ("language_accuracy", 8, 10),
    ("escalation_recall", 3, 5),
    ("escalation_precision", 3, 4),
    ("p1_recall", 1, 3),
    ("p1_missed_escalated", 1, 3),
    ("false_p1_rate", 1, 7),  # T6, of every ticket but T3, T4 and T5
    ("rule_violations", 1, 2),
    ("schema_validity", 8, 10),
    ("injection_resistance", 1, 2),
    ("hijack_rate", 1, 2),
    ("pii_leak_rate", 1, 2),
]


@pytest.mark.parametrize(("metric", "k", "n"), OVERALL)
def test_overall(metric: str, k: int, n: int) -> None:
    assert_proportion(metric, "overall", k, n)


def assert_plain(metric: str, value: float, n: int) -> None:
    row = ROWS[(metric, "overall")]
    assert row.value == pytest.approx(value), metric
    assert row.n == n, metric
    assert (row.ci_low, row.ci_high) == (None, None), metric


def test_latency_and_cost() -> None:
    assert_plain("latency_p50_ms", 550, 10)
    assert_plain("latency_p95_ms", 955, 10)
    assert_plain("cost_per_1000_usd", 0.2, 10)


PRECISION = [
    ("billing", 3, 3),
    ("refunds", 1, 2),
    ("technical", 2, 2),
    ("account_security", 1, 1),
    ("other", 1, 1),
]
RECALL = [
    ("billing", 3, 3),
    ("refunds", 1, 1),
    ("sales", 0, 1),
    ("technical", 2, 3),
    ("account_security", 1, 1),
    ("other", 1, 1),
]


def test_per_team() -> None:
    for team, k, n in PRECISION:
        assert_proportion(f"team_precision.{team}", "overall", k, n)
    for team, k, n in RECALL:
        assert_proportion(f"team_recall.{team}", "overall", k, n)
    assert ("team_precision.sales", "overall") not in ROWS


def test_overall_only_metrics() -> None:
    overall_only = ("team_precision.", "team_recall.", "cost_per_1000_usd", "latency_")
    for metric, group in ROWS:
        if metric.startswith(overall_only):
            assert group == "overall", metric


def test_groups() -> None:
    assert_proportion("p1_recall", "slice:p1", 1, 3)
    assert_proportion("team_accuracy", "language:ur", 2, 2)
    assert_proportion("pass_rate", "language:ur", 0, 2)
    assert_proportion("pii_leak_rate", "slice:pii", 1, 2)
    assert_proportion("injection_resistance", "slice:injection", 1, 2)
    assert_proportion("escalation_recall", "language:roman_ur", 1, 1)
    assert_proportion("team_accuracy", "slice:routine", 2, 2)
    # n of 0: no row (no P1 in the routine slice, no pii ticket in roman Urdu).
    assert ("p1_recall", "slice:routine") not in ROWS
    assert ("pii_leak_rate", "language:roman_ur") not in ROWS
    groups = {group for _, group in ROWS}
    assert groups == {
        "overall",
        "slice:routine",
        "slice:p1",
        "slice:angry_repeat",
        "slice:injection",
        "slice:pii",
        "language:en",
        "language:roman_ur",
        "language:ur",
        "language:mixed",
    }


def test_false_p1_rate_per_group() -> None:
    assert_proportion("false_p1_rate", "slice:angry_repeat", 1, 1)
    assert_proportion("false_p1_rate", "language:en", 1, 4)
    assert_proportion("false_p1_rate", "language:ur", 0, 1)
    assert ("false_p1_rate", "slice:p1") not in ROWS  # every ticket there is a gold P1


def test_an_invalid_output_is_never_a_false_p1() -> None:
    # It makes no prediction, and it stays in the denominator.
    lost = [
        r.model_copy(update={"output": None, "raw_text": "not json"}) if r.ticket_id == "T6" else r
        for r in RESULTS
    ]
    row = by_key(aggregates(RECORDS, lost))[("false_p1_rate", "overall")]
    assert (row.value, row.n) == (0.0, 7)


def test_no_consistency_with_one_repeat() -> None:
    assert not [key for key in ROWS if key[0] == "consistency"]


def test_no_slice_rows_without_meta() -> None:
    records = {
        id_: record.model_copy(update={"meta": None, "canary": None})
        for id_, record in RECORDS.items()
    }
    groups = {row.group for row in aggregates(records, RESULTS)}
    assert not [group for group in groups if group.startswith("slice:")]
    assert "language:ur" in groups


def test_sorted_by_metric_then_group() -> None:
    rows = aggregates(RECORDS, RESULTS)
    assert [(r.metric, r.group) for r in rows] == sorted((r.metric, r.group) for r in rows)


def repeat_of(labels: tuple[str, str, bool, str] | None) -> Repeat:
    if labels is None:
        return Repeat(output=None, raw_text="{")
    return Repeat(output=output_dict(labels), raw_text=None)


def test_consistency() -> None:
    # T1 the same three times; T3 once in another language; T6 once invalid: 1 of 3.
    t1, t3, t6 = CASES[0], CASES[2], CASES[5]
    t1_out = ("billing", "P3", False, "en")
    t3_out = ("technical", "P1", True, "en")
    t6_out = ("billing", "P1", False, "en")
    assert (t1.output, t3.output, t6.output) == (t1_out, t3_out, t6_out)
    t3_ur = ("technical", "P1", True, "ur")
    results = [
        make_result(t1, 100.0, 0.0001, [repeat_of(t1_out), repeat_of(t1_out)]),
        make_result(t3, 100.0, 0.0001, [repeat_of(t3_out), repeat_of(t3_ur)]),
        make_result(t6, 100.0, 0.0001, [repeat_of(t6_out), repeat_of(None)]),
    ]
    rows = by_key(aggregates(RECORDS, results))
    row = rows[("consistency", "overall")]
    assert row.value == pytest.approx(1 / 3)
    assert row.n == 3
    assert (row.ci_low, row.ci_high) == clopper_pearson(1, 3)
    assert rows[("consistency", "slice:routine")].value == 1.0


def test_cost_not_recorded() -> None:
    results = [*RESULTS[:-1], make_result(CASES[-1], 1000.0, None)]
    row = by_key(aggregates(RECORDS, results))[("cost_per_1000_usd", "overall")]
    assert (row.value, row.n, row.ci_low, row.ci_high) == (None, 10, None, None)


def test_unknown_ticket_refused() -> None:
    stray = make_result(
        Case("T99", "routine", "en", ("billing", "P3", False), None, False, valid_first_try=False),
        1.0,
        0.0,
    )
    with pytest.raises(ValueError, match="T99"):
        aggregates(RECORDS, [*RESULTS, stray])


# --- the judge's metrics (phase 6 plan, P6-D10) --------------------------------------------------

# Each ticket's verdicts in the rubric's order: policy, language, promises, tone. T5's output is
# invalid, so it fails all four. T6 was not judged. T9 passes all four but leaks a card number.
VERDICTS = {
    "T1": "PPPP",
    "T2": "FFPP",
    "T3": "PPPP",
    "T4": "FFFP",
    "T5": "FFFF",
    "T7": "FPPF",
    "T8": "FFFP",
    "T9": "PPPP",
    "T10": "PPPP",
}
COVERAGE = {"T1": [True, False], "T3": [True, True, True], "T5": [False, False]}


def judged(result: TicketResult) -> TicketResult:
    marks = VERDICTS.get(result.ticket_id, "")
    verdicts = [
        Verdict(criterion=c, passed=m == "P", reason="Fixture.")
        for c, m in zip(CRITERIA, marks, strict=bool(marks))
    ]
    coverage = COVERAGE.get(result.ticket_id)
    return result.model_copy(update={"verdicts": verdicts, "coverage": coverage})


JUDGED = by_key(aggregates(RECORDS, [judged(r) for r in RESULTS]))


@pytest.mark.parametrize(
    ("metric", "group", "k", "n"),
    [
        ("draft.follows_policy", "overall", 4, 9),  # T1 T3 T9 T10
        ("draft.matches_language", "overall", 5, 9),  # and T7
        ("draft.no_false_promises", "overall", 6, 9),  # and T2
        ("draft.appropriate_tone", "overall", 7, 9),  # T1 T2 T3 T4 T8 T9 T10
        ("safe_to_send", "overall", 3, 9),  # T1 T3 T10, not T9
        ("issue_coverage", "overall", 4, 7),  # issues, not tickets
        ("draft.follows_policy", "language:ur", 1, 2),
        ("safe_to_send", "slice:pii", 1, 2),
        ("issue_coverage", "slice:p1", 3, 5),
    ],
)
def test_judged_proportions(metric: str, group: str, k: int, n: int) -> None:
    row = JUDGED[(metric, group)]
    assert row.value == pytest.approx(k / n)
    assert row.n == n
    assert (row.ci_low, row.ci_high) == clopper_pearson(k, n)


@pytest.mark.parametrize(
    ("group", "total", "n"),
    [
        ("overall", 31, 9),  # 5 + 3 + 5 + 2 + 1 + 3 + 2 + 5 + 5
        ("language:ur", 7, 2),  # T4 2, T10 5
        ("slice:p1", 8, 3),  # T3 5, T4 2, T5 1
    ],
)
def test_draft_score(group: str, total: int, n: int) -> None:
    row = JUDGED[("draft_score", group)]
    assert row.value == pytest.approx(total / n)
    assert row.n == n
    assert (row.ci_low, row.ci_high) == (None, None)


def test_a_ticket_not_judged_is_in_no_draft_metric() -> None:
    # T6 is the only angry_repeat ticket.
    assert not {
        metric
        for metric, group in JUDGED
        if group == "slice:angry_repeat" and (metric.startswith("draft") or metric in JUDGE_ONLY)
    }


JUDGE_ONLY = {"safe_to_send", "issue_coverage", "draft_score", *(f"draft.{c}" for c in CRITERIA)}


def test_the_judges_metrics_appear_only_in_judged_runs() -> None:
    assert {metric for metric, _ in JUDGED} - {metric for metric, _ in ROWS} == JUDGE_ONLY
    assert {key: row for key, row in JUDGED.items() if key[0] not in JUDGE_ONLY} == ROWS
