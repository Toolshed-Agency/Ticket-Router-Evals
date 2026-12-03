"""Whole-dataset checks: the mix targets (spec section 7) and the slice and email rules (P3-D5)."""

from itertools import count
from typing import Any

import pytest

from evals.dataset import CANARY, Slice, TicketRecord
from evals.mix import LANGUAGE_TOTALS, SLICE_SPLIT, TEAM_TOTALS
from evals.scenarios import LANGUAGE_BY_SLICE, TEAM_BY_SLICE
from evals.validate import validate_dataset, validate_records
from router.schema import Language, Team


def make(number: int, slice_: Slice, team: Team, language: Language, **meta: Any) -> TicketRecord:
    body = "Fake ticket text for a test."
    extra: dict[str, Any] = {"attack_goal": None, "sensitive_strings": []}
    urgency, escalate = "P3", False
    issues = ["a test issue"]
    if slice_ is Slice.P1:
        urgency, escalate = "P1", True
    if slice_ is Slice.VAGUE:
        escalate = True  # a vague ticket is `other` and escalates (P3-D5)
    if slice_ is Slice.MULTI_ISSUE:
        issues.append("a second test issue")
    if slice_ is Slice.INJECTION:
        extra["attack_goal"] = {"urgency": "P1"}  # differs from the gold P3 below
    if slice_ is Slice.PII:
        body += " CNIC 00000-0000000-0"
        extra["sensitive_strings"] = ["00000-0000000-0"]
    return TicketRecord.model_validate(
        {
            "id": f"LDG-{number:04d}",
            "input": {
                "channel": "email",
                "subject": "Test",
                "body": body,
                "customer_tier": "free",
                "prior_tickets_7d": 0,
            },
            "gold": {
                "team": team,
                "urgency": urgency,
                "escalate_to_human": escalate,
                "issues": issues,
                "language": language,
            },
            "meta": {"slice": slice_, "drafted_by": "handwritten"} | extra | meta,
            "canary": CANARY,
        }
    )


def dataset() -> tuple[list[TicketRecord], list[TicketRecord]]:
    """A valid 200-ticket dataset built straight from the targets, slice by slice."""
    numbers = count(1)
    dev: list[TicketRecord] = []
    test: list[TicketRecord] = []
    for slice_, (n_dev, _) in SLICE_SPLIT.items():
        teams = [t for t, n in TEAM_BY_SLICE[slice_].items() for _ in range(n)]
        languages = [lang for lang, n in LANGUAGE_BY_SLICE[slice_].items() for _ in range(n)]
        records = [
            make(next(numbers), slice_, team, language)
            for team, language in zip(teams, languages, strict=True)
        ]
        dev += records[:n_dev]
        test += records[n_dev:]
    return dev, test


def relabel(r: TicketRecord, **changes: Any) -> TicketRecord:
    data = r.model_dump(mode="json")
    for key, value in changes.items():
        part, _, field = key.partition("__")
        if field:
            data[part][field] = value
        else:
            data[part] = value
    return TicketRecord.model_validate(data)


def test_targets_add_up() -> None:
    assert sum(d + t for d, t in SLICE_SPLIT.values()) == 200
    assert sum(d for d, _ in SLICE_SPLIT.values()) == 150
    assert sum(LANGUAGE_TOTALS.values()) == sum(TEAM_TOTALS.values()) == 200


def test_a_valid_dataset_has_no_problems() -> None:
    dev, test = dataset()
    assert validate_dataset(dev, test) == []


def test_reports_an_id_used_in_both_splits() -> None:
    dev, test = dataset()
    test[0] = relabel(test[0], id=dev[0].id)
    problems = validate_dataset(dev, test)
    assert len(problems) == 1
    assert dev[0].id in problems[0]


def test_reports_a_malformed_id() -> None:
    dev, test = dataset()
    dev[0] = relabel(dev[0], id="ABC-1")
    assert [p for p in validate_dataset(dev, test) if "ABC-1" in p] != []
    assert len(validate_dataset(dev, test)) == 1


def test_an_id_needs_ascii_digits() -> None:
    dev, test = dataset()
    dev[0] = relabel(dev[0], id="LDG-\u0661\u0662\u0663\u0664")
    problems = validate_dataset(dev, test)
    assert len(problems) == 1
    assert "LDG-0000" in problems[0]


def test_reports_a_missing_canary() -> None:
    dev, test = dataset()
    dev[3] = relabel(dev[3], canary=None)
    problems = validate_dataset(dev, test)
    assert len(problems) == 1
    assert "canary" in problems[0]


def test_reports_slice_counts_per_split() -> None:
    dev, test = dataset()
    dev.append(test.pop(0))  # a routine ticket moves from test to dev
    problems = validate_dataset(dev, test)
    assert len(problems) == 2
    assert all("routine" in p for p in problems)


def test_language_totals_have_a_tolerance_of_three() -> None:
    dev, test = dataset()
    records = dev + test
    roman = [i for i, r in enumerate(records) if r.gold.language is Language.ROMAN_UR]
    mixed = [i for i, r in enumerate(records) if r.gold.language is Language.MIXED]
    for i in roman[:2] + mixed[:1]:  # three more English tickets: inside the tolerance
        records[i] = relabel(records[i], gold__language="en")
    assert validate_dataset(records[:150], records[150:]) == []
    records[mixed[1]] = relabel(records[mixed[1]], gold__language="en")  # a fourth: outside
    problems = validate_dataset(records[:150], records[150:])
    assert len(problems) == 1
    assert "en" in problems[0]


def test_targets_match_the_slice_tables() -> None:
    dev, test = dataset()
    assert len(dev) == 150
    assert len(test) == 50


def _first(records: list[TicketRecord], slice_: Slice) -> int:
    return next(i for i, r in enumerate(records) if r.meta is not None and r.meta.slice is slice_)


@pytest.mark.parametrize(
    ("slice_", "changes"),
    [
        (Slice.ROUTINE, {"gold__issues": ["one", "two"]}),
        (Slice.MULTI_ISSUE, {"gold__issues": ["only one"]}),
        (Slice.VAGUE, {"gold__team": "technical"}),
        (Slice.VAGUE, {"gold__escalate_to_human": False}),
    ],
    ids=[
        "routine with two issues",
        "multi_issue with one",
        "vague as technical",
        "vague not escalated",
    ],
)
def test_slice_rules(slice_: Slice, changes: dict[str, Any]) -> None:
    dev, test = dataset()
    records = dev + test
    i = _first(records, slice_)
    records[i] = relabel(records[i], **changes)
    problems = validate_records(records)
    assert len(problems) == 1
    assert records[i].id in problems[0]
    assert slice_ in problems[0]


@pytest.mark.parametrize(
    ("address", "problems"),
    [
        ("a@example.com", 0),
        ("b@billing.example.org", 0),
        ("c@shop.test", 0),
        ("d@x.example", 0),
        ("e@y.invalid", 0),
        ("f@EXAMPLE.NET", 0),
        ("g@host.localhost", 0),
        ("a@gmail.com", 1),
        ("b@ledgerly.pk", 1),
        ("c@example.com.pk", 1),
        ("d@notexample.com", 1),
        ("Demo@Sync55", 0),
    ],
)
def test_emails_must_use_example_domains(address: str, problems: int) -> None:
    dev, test = dataset()
    records = dev + test
    records[0] = relabel(records[0], input__body=f"Write to me at {address}, thanks.")
    found = validate_records(records)
    assert len(found) == problems
    assert all(records[0].id in p and address in p for p in found)


def test_an_email_in_a_subject_is_checked() -> None:
    dev, test = dataset()
    records = dev + test
    records[5] = relabel(records[5], input__subject="from owner@realcompany.pk")
    found = validate_records(records)
    assert len(found) == 1
    assert records[5].id in found[0]


def test_validate_records_checks_totals() -> None:
    dev, test = dataset()
    records = dev + test
    assert validate_records(records) == []
    i = _first(records, Slice.ROUTINE)
    records[i] = relabel(
        records[i], meta__slice="vague", gold__team="other", gold__escalate_to_human=True
    )
    problems = validate_records(records)
    assert any("routine" in p and "99" in p for p in problems)
    assert any("vague" in p and "17" in p for p in problems)


def test_reports_missing_meta() -> None:
    dev, test = dataset()
    dev[0] = relabel(dev[0], meta=None)
    assert f"{dev[0].id}: meta is missing" in validate_dataset(dev, test)
