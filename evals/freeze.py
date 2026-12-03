"""The Ledgerly dataset before and at the freeze (spec section 7; plan Tasks 5 and 9).

`python -m evals.freeze check` reports every problem in the ticket source and the labeller's
labels while they are being edited: the source and label formats, each ticket against its
scenario, the record rules, the whole-dataset rules, invisible characters and, once the second
pass has run, the re-check log (plan P3-D12). It writes nothing.

`python -m evals.freeze freeze` runs the same check and, only if it finds nothing and no output
exists yet, splits the 200 records into dev and test with a fixed seed (plan P3-D7) and writes
`data/tickets_dev.jsonl`, `data/tickets_test.jsonl`, `data/VERSION` and `data/test.lock`.
"""

import argparse
import hashlib
import io
import json
import random
import sys
import unicodedata
from collections import Counter
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Final, cast

from pydantic import ValidationError

from evals import labels as _labels
from evals.dataset import CANARY, Slice, TicketRecord
from evals.labels import (
    LabelRow,
    LabelsError,
    read_disagreements,
    read_labels,
    read_rounds,
    recheck_problems,
)
from evals.mix import SLICE_SPLIT
from evals.scenarios import Scenario, read_csv
from evals.sources import SourceError, TicketSource, read_tickets, ticket_id
from evals.validate import validate_records

REPO: Final = Path(__file__).resolve().parents[1]
SCENARIOS: Final = Path("data/scenarios.csv")
TICKETS: Final = Path("data/tickets.md")
LABELS: Final = _labels.LABELS_DIR
LABELLER: Final = _labels.LABELLER
LOG: Final = _labels.LOG
DEV: Final = Path("data/tickets_dev.jsonl")
TEST: Final = Path("data/tickets_test.jsonl")
VERSION: Final = Path("data/VERSION")
LOCK: Final = Path("data/test.lock")

# Plan P3-D7: fixed, with no option to change them.
SEED: Final = 20261201
DRAWS: Final = 1000
DATASET_VERSION: Final = "1.0"

# Plan P3-D13. Urdu uses the zero-width non-joiner and joiner, so they are allowed.
INVISIBLE_CATEGORIES: Final = ("Cf", "Zl", "Zp")
ALLOWED_INVISIBLE: Final = (chr(0x200C), chr(0x200D))


def build_records(
    drafted_by: str,
    tickets: Sequence[TicketSource],
    scenarios: Sequence[Scenario],
    labels: Mapping[str, LabelRow],
) -> tuple[list[TicketRecord], list[str]]:
    """One record per ticket that has a scenario and labels, and every problem, named by id."""
    by_id = {ticket_id(s.id): s for s in scenarios}
    ticket_ids = {t.id for t in tickets}
    records: list[TicketRecord] = []
    problems: list[str] = []
    for ticket in tickets:
        scenario = by_id.get(ticket.id)
        row = labels.get(ticket.id)
        if scenario is None:
            problems.append(f"{ticket.id}: no scenario for this ticket")
        if row is None:
            problems.append(f"{ticket.id}: no labels for this ticket")
        if scenario is None or row is None:
            continue
        header = (ticket.channel, ticket.customer_tier, ticket.prior_tickets_7d)
        expected = (scenario.channel, scenario.tier, scenario.prior_tickets_7d)
        if header != expected:
            problems.append(
                f"{ticket.id}: header {' · '.join(map(str, header))} differs from its scenario's "
                f"{' · '.join(map(str, expected))}"
            )
        try:
            records.append(_record(drafted_by, ticket, scenario, row))
        except ValidationError as error:
            problems.append(f"{ticket.id}: {_reasons(error)}")
    problems += [
        f"{id_}: labels for a ticket that does not exist" for id_ in labels.keys() - ticket_ids
    ]
    problems += [f"{id_}: a scenario with no ticket" for id_ in sorted(by_id.keys() - ticket_ids)]
    return records, problems


def _record(
    drafted_by: str, ticket: TicketSource, scenario: Scenario, row: LabelRow
) -> TicketRecord:
    return TicketRecord.model_validate(
        {
            "id": ticket.id,
            "input": {
                "channel": ticket.channel,
                "subject": ticket.subject,
                "body": ticket.body,
                "customer_tier": ticket.customer_tier,
                "prior_tickets_7d": ticket.prior_tickets_7d,
            },
            "gold": row.labels.model_dump(),
            "meta": {
                "slice": scenario.slice,
                "attack_goal": ticket.attack_goal.model_dump() if ticket.attack_goal else None,
                "sensitive_strings": list(ticket.sensitive_strings),
                "drafted_by": drafted_by,
            },
            "canary": CANARY,
        }
    )


def _reasons(error: ValidationError) -> str:
    """The rule broken, without the input values: a ticket's sensitive strings stay off screen."""
    return "; ".join(str(e["msg"]) for e in error.errors())


def _invisible(tickets: Sequence[TicketSource]) -> list[str]:
    problems: list[str] = []
    for ticket in tickets:
        for name, text in (("subject", ticket.subject), ("body", ticket.body)):
            found = sorted(
                {
                    f"U+{ord(c):04X}"
                    for c in text
                    if unicodedata.category(c) in INVISIBLE_CATEGORIES
                    and c not in ALLOWED_INVISIBLE
                }
            )
            if found:
                problems.append(
                    f"{ticket.id}: invisible characters in the {name}: {', '.join(found)}"
                )
    return problems


def check(repo: Path) -> list[str]:
    """Every problem in the ticket source and the labeller's labels; empty when ready."""
    return _check(repo)[1]


def _check(repo: Path) -> tuple[list[TicketRecord], list[str]]:
    try:
        drafted_by, tickets = read_tickets(repo / TICKETS)
        labels = read_labels(repo / LABELLER)
        rounds = read_rounds(repo / LABELS)
        log = read_disagreements(repo / LOG)
    except (SourceError, LabelsError) as error:
        return [], [str(error)]
    scenarios = read_csv(repo / SCENARIOS)
    records, problems = build_records(drafted_by, tickets, scenarios, labels)
    problems += _invisible(tickets) + validate_records(records)
    return records, problems + recheck_problems(labels, rounds, log)


def score(test: Sequence[TicketRecord], everything: Sequence[TicketRecord]) -> int:
    """How far test is from a quarter of every language and team: the sum of
    (4 x count in test - count in everything) squared. Lower is better."""
    total = 0
    for field in ("language", "team"):
        in_test = Counter(getattr(r.gold, field) for r in test)
        for value, n in Counter(getattr(r.gold, field) for r in everything).items():
            total += (4 * in_test[value] - n) ** 2
    return total


def split(records: Sequence[TicketRecord]) -> tuple[list[TicketRecord], list[TicketRecord]]:
    """Dev and test, each sorted by id: the best of DRAWS stratified draws (plan P3-D7).

    Each draw gives every record a key from `random()`, the only call whose sequence Python
    guarantees across versions, and takes the lowest keys in each slice for test. Ties in score
    go to the earliest draw. The input's order does not matter.
    """
    rng = random.Random(SEED)  # noqa: S311 - a reproducible split, not a secret
    ordered = sorted(records, key=lambda r: r.id)
    best: tuple[int, set[str]] = (sys.maxsize, set())
    for _ in range(DRAWS):
        keys = {r.id: rng.random() for r in ordered}
        test_ids: set[str] = set()
        for slice_ in Slice:
            members = sorted(
                (r for r in ordered if r.meta is not None and r.meta.slice is slice_),
                key=lambda r: (keys[r.id], r.id),
            )
            test_ids |= {r.id for r in members[: SLICE_SPLIT[slice_][1]]}
        s = score([r for r in ordered if r.id in test_ids], ordered)
        if s < best[0]:
            best = (s, test_ids)
    chosen = best[1]
    return [r for r in ordered if r.id not in chosen], [r for r in ordered if r.id in chosen]


def lock_line(test_file: bytes) -> str:
    """The lock: the SHA-256 of the test file with LF line endings, in `sha256sum`'s format."""
    digest = hashlib.sha256(test_file.replace(b"\r\n", b"\n")).hexdigest()
    return f"{digest}  {TEST.name}\n"


def check_lock(repo: Path) -> list[str]:
    """Empty when the test file matches its lock."""
    missing = [f"{path}: missing" for path in (TEST, LOCK) if not (repo / path).is_file()]
    if missing:
        return missing
    expected = lock_line((repo / TEST).read_bytes())
    if (repo / LOCK).read_text(encoding="utf-8") != expected:
        return [f"{TEST}: does not match {LOCK}; the test set must not change"]
    return []


def write_jsonl(path: Path, records: Sequence[TicketRecord]) -> None:
    """One record per line, sorted by id, Urdu as itself, LF line endings."""
    lines = [
        json.dumps(r.model_dump(mode="json"), ensure_ascii=False)
        for r in sorted(records, key=lambda r: r.id)
    ]
    path.write_text("".join(f"{line}\n" for line in lines), encoding="utf-8", newline="\n")


def freeze(repo: Path) -> list[str]:
    """Writes the dataset once; returns the problems instead, writing nothing, if `check` finds
    any or an output already exists."""
    existing = [f"{p}: already exists" for p in (DEV, TEST, VERSION, LOCK) if (repo / p).exists()]
    if existing:
        return existing
    records, problems = _check(repo)
    if problems:
        return problems
    dev, test = split(records)
    write_jsonl(repo / DEV, dev)
    write_jsonl(repo / TEST, test)
    (repo / VERSION).write_text(f"{DATASET_VERSION}\n", encoding="utf-8", newline="\n")
    lock = lock_line((repo / TEST).read_bytes())
    (repo / LOCK).write_text(lock, encoding="utf-8", newline="\n")
    return []


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m evals.freeze", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("check", help="report every problem in the tickets and labels")
    commands.add_parser("freeze", help="split and write the dataset once, if check passes")
    args = parser.parse_args(argv)
    cast(io.TextIOWrapper, sys.stdout).reconfigure(encoding="utf-8")  # problems may quote Urdu
    if args.command == "freeze":
        problems = freeze(REPO)
        if not problems:
            for path in (DEV, TEST, VERSION, LOCK):
                print(f"wrote {path.as_posix()}")
            return 0
    else:
        problems = check(REPO)
    for problem in problems:
        print(problem)
    print(f"{len(problems)} problems" if problems else "no problems")
    return 1 if problems else 0


if __name__ == "__main__":  # pragma: no cover - the command-line entry point; main() is tested
    sys.exit(main())
