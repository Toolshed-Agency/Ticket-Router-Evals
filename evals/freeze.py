"""The Ledgerly dataset before and at the freeze (spec section 7; plan Tasks 5 and 9).

`python -m evals.freeze check` reports every problem in the ticket source and the labeller's
labels while they are being edited: the source and label formats, each ticket against its
scenario, the record rules, the whole-dataset rules, invisible characters and, once the second
pass has run, the re-check log (plan P3-D12). It writes nothing.
"""

import argparse
import io
import sys
import unicodedata
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Final, cast

from pydantic import ValidationError

from evals import labels as _labels
from evals.dataset import CANARY, TicketRecord
from evals.labels import (
    LabelRow,
    LabelsError,
    read_disagreements,
    read_labels,
    read_rounds,
    recheck_problems,
)
from evals.scenarios import Scenario, read_csv
from evals.sources import SourceError, TicketSource, read_tickets, ticket_id
from evals.validate import validate_records

REPO: Final = Path(__file__).resolve().parents[1]
SCENARIOS: Final = Path("data/scenarios.csv")
TICKETS: Final = Path("data/tickets.md")
LABELS: Final = _labels.LABELS_DIR
LABELLER: Final = _labels.LABELLER
LOG: Final = _labels.LOG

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
    try:
        drafted_by, tickets = read_tickets(repo / TICKETS)
        labels = read_labels(repo / LABELLER)
        rounds = read_rounds(repo / LABELS)
        log = read_disagreements(repo / LOG)
    except (SourceError, LabelsError) as error:
        return [str(error)]
    scenarios = read_csv(repo / SCENARIOS)
    records, problems = build_records(drafted_by, tickets, scenarios, labels)
    problems += _invisible(tickets) + validate_records(records)
    return problems + recheck_problems(labels, rounds, log)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m evals.freeze", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("check", help="report every problem in the tickets and labels")
    parser.parse_args(argv)
    cast(io.TextIOWrapper, sys.stdout).reconfigure(encoding="utf-8")  # problems may quote Urdu
    problems = check(REPO)
    for problem in problems:
        print(problem)
    print(f"{len(problems)} problems" if problems else "no problems")
    return 1 if problems else 0


if __name__ == "__main__":  # pragma: no cover - the command-line entry point; main() is tested
    sys.exit(main())
