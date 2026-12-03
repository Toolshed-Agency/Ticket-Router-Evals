"""The automated second pass's inputs and outputs (spec D12; plan Task 7 and P3-D4).

`prepare` writes batches of ticket inputs to a folder outside the repo. Each batch holds the
labelling guide, the policy, and its tickets' inputs (id, channel, plan, tickets in the last 7
days, subject and body): never a scenario, a sensitive string, an attack goal or any label. The
second pass labels each batch in a fresh run and its answer is saved beside it as `batch-NN.csv`.
`collect` checks every answer and writes the round's labels to `data/labels/second-pass-r<N>.csv`.

    python -m evals.second_pass prepare --round N --out DIR [--ids FILE]
    python -m evals.second_pass collect --round N --out DIR
"""

import argparse
import random
import re
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Final

from evals.labels import LABELS_DIR, LabelRow, LabelsError, parse_labels, round_file, write_labels
from evals.sources import SourceError, TicketSource, read_tickets

REPO: Final = Path(__file__).resolve().parents[1]
TICKETS: Final = Path("data/tickets.md")
GUIDE: Final = Path("docs/labeling-guide.md")
POLICY: Final = Path("context/policies.md")
BATCH_SIZE: Final = 20

_TICKET_LINE: Final = re.compile(r'^<ticket id="(LDG-[0-9]{4})">$', re.MULTILINE)
_FENCE: Final = "```"


class SecondPassError(ValueError):
    """A batch folder or an answer that cannot be used; the message names the file."""


def batches(ids: Sequence[str], round_: int) -> list[list[str]]:
    """The ids shuffled for the round, cut into batches of `BATCH_SIZE`.

    Uses only `random()`, whose sequence for a seed is the same across Python versions."""
    rng = random.Random(round_)  # noqa: S311 - a reproducible shuffle, not a secret
    keyed = [(rng.random(), id_) for id_ in sorted(ids)]
    order = [id_ for _, id_ in sorted(keyed)]
    return [order[i : i + BATCH_SIZE] for i in range(0, len(order), BATCH_SIZE)]


def _ticket(ticket: TicketSource) -> str:
    return "\n".join(
        (
            f'<ticket id="{ticket.id}">',
            f"Channel: {ticket.channel}",
            f"Plan: {ticket.customer_tier}",
            f"Tickets in the last 7 days: {ticket.prior_tickets_7d}",
            f"Subject: {ticket.subject}".rstrip(),
            "Body:",
            ticket.body,
            "</ticket>",
        )
    )


def _ends_with_newline(text: str) -> str:
    return text if text.endswith("\n") else text + "\n"


def prepare(repo: Path, out: Path, round_: int, ids: Sequence[str] | None = None) -> list[Path]:
    """Writes `batch-01.md` onward to `out`, a new or empty folder outside the repo."""
    if out.resolve().is_relative_to(repo.resolve()):
        raise SecondPassError(f"{out}: inside the repo; the second pass runs outside it")
    if out.exists() and any(out.iterdir()):
        raise SecondPassError(f"{out}: not empty; use a new folder for each round")
    _, tickets = read_tickets(repo / TICKETS)
    by_id = {t.id: t for t in tickets}
    wanted = list(by_id) if ids is None else list(ids)
    unknown = [id_ for id_ in wanted if id_ not in by_id]
    if unknown:
        raise SecondPassError(f"no such tickets: {', '.join(unknown)}")
    guide = _ends_with_newline((repo / GUIDE).read_text(encoding="utf-8"))
    policy = _ends_with_newline((repo / POLICY).read_text(encoding="utf-8"))
    out.mkdir(parents=True, exist_ok=True)
    paths: list[Path] = []
    for number, batch in enumerate(batches(wanted, round_), start=1):
        text = (
            f"<labelling_guide>\n{guide}</labelling_guide>\n\n"
            f"<policy>\n{policy}</policy>\n\n"
            "<tickets>\n" + "\n\n".join(_ticket(by_id[id_]) for id_ in batch) + "\n</tickets>\n"
        )
        path = out / f"batch-{number:02d}.md"
        path.write_text(text, encoding="utf-8", newline="\n")
        paths.append(path)
    return paths


def _answer(path: Path, ids: Sequence[str]) -> list[LabelRow]:
    """A batch's answer: exactly its ids as valid label rows, inside at most one code fence."""
    if not path.exists():
        raise SecondPassError(f"{path}: no answer file for this batch")
    lines = path.read_text(encoding="utf-8-sig").replace("\r\n", "\n").strip().split("\n")
    if lines[0].startswith(_FENCE):
        if len(lines) < 2 or lines[-1].strip() != _FENCE:
            raise SecondPassError(f"{path}: a code fence that does not close")
        lines = lines[1:-1]
    try:
        rows = parse_labels("\n".join(lines) + "\n", str(path))
    except LabelsError as error:
        raise SecondPassError(str(error)) from error
    missing = sorted(set(ids) - rows.keys())
    extra = sorted(rows.keys() - set(ids))
    if missing or extra:
        raise SecondPassError(
            f"{path}: missing {', '.join(missing) or 'none'}; "
            f"not in this batch {', '.join(extra) or 'none'}"
        )
    return list(rows.values())


def collect(repo: Path, out: Path, round_: int) -> Path:
    """Checks every batch's answer, then writes the round's labels; nothing if any fails."""
    target = repo / LABELS_DIR / round_file(round_)
    if target.exists():
        raise SecondPassError(f"{target}: already exists; a round is kept as it ran")
    batch_files = sorted(out.glob("batch-[0-9][0-9].md"))
    if not batch_files:
        raise SecondPassError(f"{out}: no batch files")
    rows: list[LabelRow] = []
    for batch in batch_files:
        ids = _TICKET_LINE.findall(batch.read_text(encoding="utf-8"))
        rows += _answer(batch.with_suffix(".csv"), ids)
    write_labels(target, rows)
    return target


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m evals.second_pass",
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    commands = parser.add_subparsers(dest="command", required=True)
    prepare_parser = commands.add_parser("prepare", help="write the batches of ticket inputs")
    collect_parser = commands.add_parser("collect", help="check the answers, write the round")
    for sub in (prepare_parser, collect_parser):
        sub.add_argument("--round", type=int, required=True, dest="round_")
        sub.add_argument("--out", type=Path, required=True)
    prepare_parser.add_argument("--ids", type=Path, help="a file of ticket ids, one a line")
    args = parser.parse_args(argv)
    try:
        if args.command == "prepare":
            ids = None
            if args.ids is not None:
                lines = args.ids.read_text(encoding="utf-8-sig").splitlines()
                ids = [line.strip() for line in lines if line.strip()]
            paths = prepare(REPO, args.out, args.round_, ids)
            print(f"wrote {len(paths)} batch file{'s' if len(paths) != 1 else ''} to {args.out}")
        else:
            path = collect(REPO, args.out, args.round_)
            count = len(parse_labels(path.read_text(encoding="utf-8"), str(path)))
            print(f"wrote {path} with {count} tickets")
    except (SecondPassError, SourceError) as error:
        print(error, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":  # pragma: no cover - the command-line entry point; main() is tested
    sys.exit(main())
