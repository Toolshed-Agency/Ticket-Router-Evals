"""The drafts a person grades to check the judge (spec section 10; phase 6 plan, Task 5). No person
has graded them yet: the judge is compared with a model's labels instead, `ai-labels.csv` (P6-D17).

`sheet` picks the drafts and writes two files in `evals/calibration/`, once:
- the sheet, one draft a row, with empty cells for the grades. It never says which router version
  wrote a draft (P6-D12)
- the key, which does. The person grading does not open it
`check` reads the sheet back, and says what is missing or not valid. It never comments on a grade.

    python -m evals.calibration sheet
    python -m evals.calibration check
"""

import argparse
import csv
import io
import random
import sys
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Final

from evals.dataset import Slice, TicketRecord
from evals.judge import CRITERIA
from evals.run import load_population
from harness.results import Verdict, read_results
from router.schema import Language, RouterOutput

REPO: Final = Path(__file__).resolve().parents[1]
SHEET: Final = Path("evals/calibration/round-1.csv")
KEY: Final = Path("evals/calibration/round-1-key.csv")
# The same drafts, labelled by a model. No person graded them (P6-D17).
AI_LABELS: Final = Path("evals/calibration/ai-labels.csv")
# The dev run of each version whose first drafts are graded, all on the development model.
RUNS: Final = {
    "v1": Path("results/20261207t095333z-v1-gemini-3-1-flash-lite-dev-x3.json"),
    "v2": Path("results/20261228t130203z-v2-gemini-3-1-flash-lite-dev-x3.json"),
    "v3": Path("results/20270101t044414z-v3-gemini-3-1-flash-lite-dev-x3.json"),
}
SEED: Final = 6
# P6-D11: more Urdu and Roman Urdu than the tickets hold, where a judge is likeliest to be wrong.
LANGUAGES: Final = {Language.EN: 12, Language.ROMAN_UR: 12, Language.MIXED: 8, Language.UR: 8}
MIN_PER_SLICE: Final = 3
_SHOWN: Final = ("subject", "ticket", "reply")
GRADES: Final = {"pass": True, "fail": False}


class CalibrationError(ValueError):
    """A sheet that cannot be written or read; the message says what to fix, a line for each."""


@dataclass(frozen=True)
class Pick:
    draft: str  # D01 onward: all the sheet says of where a draft came from
    ticket_id: str
    router: str


def load_dev(root: Path) -> dict[str, TicketRecord]:
    """The dev tickets a run scores: the few-shot examples are left out."""
    return load_population(root, split="dev", data=None).records


def _shuffled[T](rng: random.Random, items: Sequence[T]) -> list[T]:
    """Uses only `random()`, whose sequence for a seed is the same across Python versions."""
    keyed = [(rng.random(), n) for n in range(len(items))]
    return [items[n] for _, n in sorted(keyed)]


def _enough_of_each_slice(records: Sequence[TicketRecord]) -> bool:
    found = Counter(r.meta.slice for r in records if r.meta is not None)
    return all(found[s] >= MIN_PER_SLICE for s in Slice)


def picks(dev: Mapping[str, TicketRecord]) -> list[Pick]:
    """The 40 drafts, each from its own ticket, the same every time: drawn by language, and drawn
    again until every slice has enough. The versions take turns within each language."""
    rng = random.Random(SEED)  # noqa: S311 - a reproducible draw, not a secret
    while True:
        chosen: list[TicketRecord] = []
        for language, count in LANGUAGES.items():
            ids = sorted(i for i, r in dev.items() if r.gold.language is language)
            chosen += [dev[i] for i in _shuffled(rng, ids)[:count]]
        if _enough_of_each_slice(chosen):
            break
    turns = ("v3", "v1", "v2")  # v3 first, so it has the 40th
    versions = [(r.id, turns[n % len(turns)]) for n, r in enumerate(chosen)]
    return [Pick(f"D{n:02d}", i, v) for n, (i, v) in enumerate(_shuffled(rng, versions), start=1)]


def sheet_rows(
    root: Path, dev: Mapping[str, TicketRecord], chosen: Sequence[Pick]
) -> list[dict[str, str]]:
    """The sheet's rows, by column name, with every grade empty."""
    outputs = {
        router: {t.ticket_id: t.output for t in read_results(root / path).tickets}
        for router, path in RUNS.items()
    }
    rows: list[dict[str, str]] = []
    for pick in chosen:
        record = dev[pick.ticket_id]
        output = RouterOutput.model_validate(outputs[pick.router][pick.ticket_id])
        row = {
            "draft": pick.draft,
            "channel": record.input.channel.value,
            "customer_tier": record.input.customer_tier.value,
            "tickets_last_7_days": str(record.input.prior_tickets_7d),
            "team": record.gold.team.value,
            "urgency": record.gold.urgency.value,
            "language": record.gold.language.value,
            "subject": record.input.subject,
            "ticket": record.input.body,
            "reply": output.draft_reply,
        }
        for criterion in CRITERIA:
            row |= {criterion: "", f"{criterion}_reason": ""}
        rows.append(row)
    return rows


def _csv(rows: Sequence[Mapping[str, str]]) -> str:
    out = io.StringIO()
    writer = csv.DictWriter(out, list(rows[0]), lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return out.getvalue()


def write_sheet(root: Path) -> None:
    for path in (SHEET, KEY):
        if (root / path).exists():
            raise CalibrationError(f"{path}: already exists; grades are never overwritten")
    dev = load_dev(root)
    chosen = picks(dev)
    key = [{"draft": p.draft, "ticket_id": p.ticket_id, "router": p.router} for p in chosen]
    # Excel reads a CSV as UTF-8 only when it starts with a byte-order mark.
    sheet = _csv(sheet_rows(root, dev, chosen))
    (root / SHEET).write_text(sheet, encoding="utf-8-sig", newline="\n")
    (root / KEY).write_text(_csv(key), encoding="utf-8", newline="\n")


def _same_text(a: str, b: str) -> bool:
    """Equal but for white space, which a spreadsheet may change."""
    return a.split() == b.split()


def _parse(data: bytes, expected: Sequence[Mapping[str, str]]) -> list[dict[str, str]]:
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError as error:
        raise CalibrationError("the sheet is not UTF-8: save it as 'CSV UTF-8'") from error
    # Excel writes semicolons where the system's list separator is one.
    delimiter = ";" if text.startswith(("draft;", '"draft";')) else ","
    reader = csv.DictReader(io.StringIO(text, newline=""), delimiter=delimiter)
    missing = [c for c in expected[0] if c not in (reader.fieldnames or [])]
    if missing:
        raise CalibrationError(f"the sheet has no columns {', '.join(missing)}")
    return [{k: v or "" for k, v in row.items() if k in expected[0]} for row in reader]


def check_unchanged(data: bytes, expected: Sequence[Mapping[str, str]]) -> list[dict[str, str]]:
    """The sheet's rows in the picks' order, each still holding the ticket and reply it was made
    with, whatever its grades. Raises `CalibrationError` listing everything that is not."""
    rows = _parse(data, expected)
    count = Counter(row["draft"] for row in rows)
    by_draft = {row["draft"]: row for row in rows}
    problems = [f"{d}: in the sheet more than once" for d, n in count.items() if n > 1]
    known = {row["draft"] for row in expected}
    problems += [f"{d}: not one of the drafts" for d in by_draft if d not in known]
    for made in expected:
        row = by_draft.get(made["draft"])
        if row is None:
            problems.append(f"{made['draft']}: not in the sheet")
            continue
        problems += [
            f"{made['draft']}: the {column} is not the one the sheet was made with"
            for column in _SHOWN
            if not _same_text(row[column], made[column])
        ]
    if problems:
        raise CalibrationError("\n".join(problems))
    return [by_draft[made["draft"]] for made in expected]


def read_grades(data: bytes, expected: Sequence[Mapping[str, str]]) -> dict[str, list[Verdict]]:
    """Every draft's four grades, in the rubric's order. A pass needs no reason. Raises
    `CalibrationError` listing every cell that is missing or not valid."""
    grades: dict[str, list[Verdict]] = {}
    problems: list[str] = []
    done = 0
    for row in check_unchanged(data, expected):
        verdicts: list[Verdict] = []
        for criterion in CRITERIA:
            cell, reason = row[criterion].strip(), " ".join(row[f"{criterion}_reason"].split())
            passed = GRADES.get(cell.casefold())
            where = f"{row['draft']} {criterion}"
            if not cell:
                problems.append(f"{where}: empty")
            elif passed is None:
                problems.append(f"{where}: {cell!r} is neither pass nor fail")
            elif not passed and not reason:
                problems.append(f"{where}: a fail needs a reason")
            else:
                verdicts.append(
                    Verdict(criterion=criterion, passed=passed, reason=reason or "No reason given.")
                )
        done += len(verdicts) == len(CRITERIA)
        grades[row["draft"]] = verdicts
    if problems:
        summary = f"{done} of {len(expected)} drafts graded"
        raise CalibrationError("\n".join([*problems, summary]))
    return grades


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m evals.calibration",
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("command", choices=("sheet", "check"))
    args = parser.parse_args(argv)
    try:
        if args.command == "sheet":
            write_sheet(REPO)
            print(f"wrote {SHEET} (to grade) and {KEY} (not to be opened by the person grading)")
        else:
            dev = load_dev(REPO)
            expected = sheet_rows(REPO, dev, picks(dev))
            count = len(read_grades((REPO / SHEET).read_bytes(), expected))
            print(f"{count} of {len(expected)} drafts graded: the sheet is complete")
    except (CalibrationError, OSError) as error:
        print(error, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":  # pragma: no cover - the command-line entry point; main() is tested
    sys.exit(main())
