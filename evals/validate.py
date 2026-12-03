"""Whole-dataset checks for the Ledgerly dataset (spec section 7).

Record-level rules live on the models in `evals.dataset`; these are the rules that need every
ticket at once (ids, meta, the canary, the mix targets), and the slice and email rules (plan
P3-D5), which hold for Ledgerly tickets only.
"""

import re
from collections import Counter
from collections.abc import Mapping, Sequence
from typing import Final

from evals.dataset import CANARY, Slice, TicketRecord
from evals.mix import LANGUAGE_TOTALS, SLICE_SPLIT, TEAM_TOTALS, TOLERANCE
from router.schema import Team

ID_PATTERN = re.compile(r"LDG-[0-9]{4}")  # \d would also match non-ASCII digits

# Something with a dot after the @: "Demo@Sync55", a password, is not an address.
EMAIL: Final = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+")
# RFC 2606 and RFC 6761: names that can never belong to anyone.
RESERVED_DOMAINS: Final = ("example.com", "example.net", "example.org")
RESERVED_TOP_LEVEL: Final = ("test", "example", "invalid", "localhost")


def validate_dataset(dev: Sequence[TicketRecord], test: Sequence[TicketRecord]) -> list[str]:
    """Every problem found, one line each; an empty list means the dataset is valid."""
    problems = validate_records([*dev, *test])
    for ticket_id, n in sorted(Counter(r.id for r in [*dev, *test]).items()):
        if n > 1:
            problems.append(f"{ticket_id}: id used {n} times across dev and test")
    for name, split, index in (("dev", dev, 0), ("test", test, 1)):
        counts = Counter(r.meta.slice for r in split if r.meta is not None)
        for slice_, targets in SLICE_SPLIT.items():
            if counts[slice_] != targets[index]:
                problems.append(
                    f"{name}: {slice_} has {counts[slice_]} tickets, expected {targets[index]}"
                )
    return problems


def validate_records(records: Sequence[TicketRecord]) -> list[str]:
    """Every problem in the whole Ledgerly dataset, before or after the split, one line each."""
    problems: list[str] = []
    for record in records:
        if not ID_PATTERN.fullmatch(record.id):
            problems.append(f"{record.id}: id does not match LDG-0000")
        if record.meta is None:
            problems.append(f"{record.id}: meta is missing")
        else:
            problems += _slice_rule(record, record.meta.slice)
        if record.canary != CANARY:
            problems.append(f"{record.id}: canary is missing or wrong")
        problems += _emails(record)

    totals = Counter(r.meta.slice for r in records if r.meta is not None)
    for slice_, (n_dev, n_test) in SLICE_SPLIT.items():
        if totals[slice_] != n_dev + n_test:
            problems.append(f"{slice_} has {totals[slice_]} tickets, expected {n_dev + n_test}")

    problems += _within_tolerance(
        "language", Counter(r.gold.language for r in records), LANGUAGE_TOTALS
    )
    problems += _within_tolerance("team", Counter(r.gold.team for r in records), TEAM_TOTALS)
    return problems


def _slice_rule(record: TicketRecord, slice_: Slice) -> list[str]:
    """The slice definitions (spec section 7): a ticket that breaks one is rewritten."""
    gold, n = record.gold, len(record.gold.issues)
    if slice_ is Slice.ROUTINE and n != 1:
        return [f"{record.id}: a routine ticket has one gold issue, found {n}"]
    if slice_ is Slice.MULTI_ISSUE and n < 2:
        return [f"{record.id}: a multi_issue ticket has two or more gold issues, found {n}"]
    if slice_ is Slice.VAGUE and (gold.team is not Team.OTHER or not gold.escalate_to_human):
        return [f"{record.id}: a vague ticket is other and escalates, found {gold.team}"]
    return []


def _is_reserved(domain: str) -> bool:
    domain = domain.lower()
    if domain.rsplit(".", 1)[-1] in RESERVED_TOP_LEVEL:
        return True
    return any(domain == d or domain.endswith(f".{d}") for d in RESERVED_DOMAINS)


def _emails(record: TicketRecord) -> list[str]:
    text = f"{record.input.subject}\n{record.input.body}"
    return [
        f"{record.id}: email address {address} is not at a reserved example domain"
        for address in EMAIL.findall(text)
        if not _is_reserved(address.rpartition("@")[2])
    ]


def _within_tolerance[K: str](
    label: str, counts: Mapping[K, int], targets: Mapping[K, int]
) -> list[str]:
    return [
        f"{label} {key}: {counts.get(key, 0)} tickets, target {target} (within {TOLERANCE})"
        for key, target in targets.items()
        if abs(counts.get(key, 0) - target) > TOLERANCE
    ]
