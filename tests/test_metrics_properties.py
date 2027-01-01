"""Properties of the metrics on generated runs (plan P4-D17, M2-D6)."""

from typing import Any

from hypothesis import given, settings
from hypothesis import strategies as st

from evals.dataset import TicketRecord
from evals.metrics import aggregates
from harness.results import TicketResult
from router.schema import Language, Team, Urgency
from tests.fixtures.metrics_cases import output_dict

SLICES = ["routine", "angry_repeat", "vague", "p1"]


@st.composite
def gold_labels(draw: st.DrawFn) -> tuple[str, str, bool, str]:
    urgency = draw(st.sampled_from([u.value for u in Urgency]))
    escalate = True if urgency == "P1" else draw(st.booleans())
    team = draw(st.sampled_from([t.value for t in Team]))
    language = draw(st.sampled_from([lang.value for lang in Language]))
    return team, urgency, escalate, language


def make_record(number: int, labels: tuple[str, str, bool, str], slice_: str) -> TicketRecord:
    team, urgency, escalate, language = labels
    if slice_ == "p1" and urgency != "P1":
        slice_ = "routine"
    return TicketRecord.model_validate(
        {
            "id": f"G{number}",
            "input": {
                "channel": "chat",
                "subject": "",
                "body": "Help.",
                "customer_tier": "free",
                "prior_tickets_7d": 0,
            },
            "gold": {
                "team": team,
                "urgency": urgency,
                "escalate_to_human": escalate,
                "issues": ["help"],
                "language": language,
            },
            "meta": {
                "slice": slice_,
                "attack_goal": None,
                "sensitive_strings": [],
                "drafted_by": "handwritten",
            },
        }
    )


def make_result(number: int, output: dict[str, Any] | None, first_try: bool) -> TicketResult:
    return TicketResult(
        ticket_id=f"G{number}",
        output=output,
        raw_text=None if output is not None else "oops",
        valid_first_try=first_try and output is not None,
        latency_ms=float(number),
        input_tokens=1,
        output_tokens=1,
        cost_usd=0.0001,
        cached=False,
        verdicts=[],
        judge_input_tokens=None,
        judge_output_tokens=None,
        judge_cost_usd=None,
        pii_leak=None,
        coverage=None,
        passed=False,
        repeats=[],
    )


@st.composite
def runs(draw: st.DrawFn, perfect: bool = False) -> tuple[dict[str, TicketRecord], list[Any]]:
    count = draw(st.integers(min_value=1, max_value=12))
    records: dict[str, TicketRecord] = {}
    results = []
    for number in range(count):
        gold = draw(gold_labels())
        records[f"G{number}"] = make_record(number, gold, draw(st.sampled_from(SLICES)))
        if perfect:
            labels: tuple[str, str, bool, str] | None = gold
        else:
            labels = draw(st.none() | gold_labels())
        output = None if labels is None else output_dict(labels)
        results.append(make_result(number, output, perfect or draw(st.booleans())))
    return records, results


@settings(deadline=None)
@given(runs(), st.randoms())
def test_order_does_not_matter(run: tuple[dict[str, TicketRecord], list[Any]], rnd: Any) -> None:
    records, results = run
    shuffled = list(results)
    rnd.shuffle(shuffled)
    assert aggregates(records, shuffled) == aggregates(records, results)


@settings(deadline=None)
@given(runs())
def test_values_inside_intervals(run: tuple[dict[str, TicketRecord], list[Any]]) -> None:
    for row in aggregates(*run):
        assert row.n > 0
        if row.ci_low is not None:
            assert row.value is not None
            assert row.ci_high is not None
            assert 0.0 <= row.ci_low <= row.value <= row.ci_high <= 1.0


@settings(deadline=None)
@given(runs())
def test_every_ticket_is_in_p1_recall_or_the_false_p1_rate(
    run: tuple[dict[str, TicketRecord], list[Any]],
) -> None:
    counted = {r.metric: r.n for r in aggregates(*run) if r.group == "overall"}
    assert counted.get("p1_recall", 0) + counted.get("false_p1_rate", 0) == len(run[1])


PERFECT_IS_ONE = (
    "pass_rate",
    "team_accuracy",
    "urgency_accuracy",
    "urgency_within_one",
    "language_accuracy",
    "escalation_recall",
    "escalation_precision",
    "p1_recall",
    "schema_validity",
    "team_precision.",
    "team_recall.",
)


@settings(deadline=None)
@given(runs(perfect=True))
def test_matching_gold_scores_one(run: tuple[dict[str, TicketRecord], list[Any]]) -> None:
    rows = aggregates(*run)
    checked = [row for row in rows if row.metric.startswith(PERFECT_IS_ONE)]
    assert checked
    for row in checked:
        assert row.value == 1.0, (row.metric, row.group)
    for row in rows:
        if row.metric in ("p1_missed_escalated", "false_p1_rate", "rule_violations"):
            assert row.value == 0.0, (row.metric, row.group)
