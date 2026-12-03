"""The label files in `data/labels/` (plan P3-D10b), and how two sets of labels are compared.

One CSV row per ticket: `id,team,urgency,escalate,language,issues,note`. `escalate` is `yes` or
`no`; issues are joined by ` | `, which never occurs inside an issue. The proposed labels, the
labeller's (gold until the freeze) and each round of the second pass share this format.

`data/disagreements.jsonl` logs the re-check (plan P3-D10c): one entry per flagged ticket per
round, with the labeller's decision. `python -m evals.labels flag --round N` adds a round's
undecided entries; `recheck_problems` holds the log to plan P3-D12's rules.
"""

import argparse
import csv
import io
import json
import re
import sys
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Final, Literal

from pydantic import BaseModel, ConfigDict, PositiveInt, ValidationError

from evals.dataset import GoldLabels

REPO: Final = Path(__file__).resolve().parents[1]
LABELS_DIR: Final = Path("data/labels")
LABELLER: Final = LABELS_DIR / "labeller.csv"
LOG: Final = Path("data/disagreements.jsonl")

HEADER: Final = ("id", "team", "urgency", "escalate", "language", "issues", "note")
# The labels a re-check compares (spec D12): never the issues' wording, only how many there are.
COMPARED: Final = ("team", "urgency", "escalate_to_human", "language", "issue_count")
ISSUE_SEPARATOR: Final = " | "

_ID: Final = re.compile(r"LDG-[0-9]{4}")  # [0-9]: \d would also match non-ASCII digits
_YES_NO: Final = {"yes": True, "no": False}
_ROUND_FILE: Final = re.compile(r"second-pass-r([1-9][0-9]*)\.csv")


class LabelsError(ValueError):
    """A label file that cannot be read; the message starts with `<path>:<line>:`."""


@dataclass(frozen=True)
class LabelRow:
    id: str
    labels: GoldLabels
    note: str


def read_labels(path: Path) -> dict[str, LabelRow]:
    """The rows by id, in file order. Tolerates a byte-order mark and CRLF line endings."""
    try:
        text = path.read_text(encoding="utf-8-sig")
    except UnicodeDecodeError as error:
        raise LabelsError(f"{path}:1: not UTF-8 text ({error.reason}); save it as UTF-8") from error
    return parse_labels(text, str(path))


def parse_labels(text: str, path: str) -> dict[str, LabelRow]:
    """The rows of a label CSV's text by id, in order; errors name `path` and the line."""
    reader = csv.reader(io.StringIO(text, newline=""))
    header = next(reader, None)
    if header is None or tuple(header) != HEADER:
        raise LabelsError(f"{path}:1: the header must be {','.join(HEADER)}")
    rows: dict[str, LabelRow] = {}
    first_line: dict[str, int] = {}
    for fields in reader:
        line = reader.line_num
        row = _parse_row(fields, f"{path}:{line}")
        if row.id in first_line:
            raise LabelsError(f"{path}:{line}: {row.id} already given on line {first_line[row.id]}")
        first_line[row.id] = line
        rows[row.id] = row
    return rows


def _parse_row(fields: list[str], where: str) -> LabelRow:
    if len(fields) != len(HEADER):
        raise LabelsError(f"{where}: expected {len(HEADER)} fields, found {len(fields)}")
    id_, team, urgency, escalate, language, issues, note = fields
    if not _ID.fullmatch(id_):
        raise LabelsError(f"{where}: not a ticket id like LDG-0001: {id_!r}")
    if escalate not in _YES_NO:
        raise LabelsError(f"{where}: escalate is yes or no, found {escalate!r}")
    try:
        labels = GoldLabels.model_validate(
            {
                "team": team,
                "urgency": urgency,
                "escalate_to_human": _YES_NO[escalate],
                "issues": issues.split(ISSUE_SEPARATOR) if issues else [],
                "language": language,
            }
        )
    except ValidationError as error:
        raise LabelsError(f"{where}: {error}") from error
    return LabelRow(id=id_, labels=labels, note=note)


def write_labels(path: Path, rows: Iterable[LabelRow]) -> None:
    """Writes the rows sorted by id, UTF-8 with LF line endings and no byte-order mark."""
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(HEADER)
    for row in sorted(rows, key=lambda r: r.id):
        labels = row.labels
        if any(ISSUE_SEPARATOR in issue for issue in labels.issues):
            raise ValueError(
                f"{row.id}: an issue holds {ISSUE_SEPARATOR!r}, which separates issues"
            )
        writer.writerow(
            (
                row.id,
                labels.team,
                labels.urgency,
                "yes" if labels.escalate_to_human else "no",
                labels.language,
                ISSUE_SEPARATOR.join(labels.issues),
                row.note,
            )
        )
    path.write_text(out.getvalue(), encoding="utf-8", newline="\n")


def differences(a: GoldLabels, b: GoldLabels) -> list[str]:
    """The names in `COMPARED` on which `a` and `b` differ, in that order."""
    found = [
        name
        for name in ("team", "urgency", "escalate_to_human", "language")
        if getattr(a, name) != getattr(b, name)
    ]
    if len(a.issues) != len(b.issues):
        found.append("issue_count")
    return found


# The re-check log (plan P3-D10c and P3-D12).


class Disagreement(BaseModel):
    """One flagged ticket in one round: both sets of labels then, and the labeller's decision."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    id: str
    round: PositiveInt
    differs: list[str]
    labeller: GoldLabels
    second_pass: GoldLabels
    decision: Literal["", "kept", "changed", "rewritten"]
    reason: str


def read_disagreements(path: Path) -> list[Disagreement]:
    """The log's entries in file order; a missing log has none."""
    if not path.exists():
        return []
    entries: list[Disagreement] = []
    lines = path.read_text(encoding="utf-8-sig").splitlines()
    for number, line in enumerate(lines, start=1):
        try:
            entries.append(Disagreement.model_validate_json(line))
        except ValidationError as error:
            raise LabelsError(f"{path}:{number}: {error}") from error
    return entries


def write_disagreements(path: Path, entries: Sequence[Disagreement]) -> None:
    """One JSON object a line, UTF-8 with non-ASCII as written, LF line endings."""
    text = "".join(
        json.dumps(entry.model_dump(mode="json"), ensure_ascii=False) + "\n" for entry in entries
    )
    path.write_text(text, encoding="utf-8", newline="\n")


def round_file(round_: int) -> str:
    return f"second-pass-r{round_}.csv"


def read_rounds(labels_dir: Path) -> dict[int, dict[str, LabelRow]]:
    """Every round of the second pass in `labels_dir`, by round number."""
    rounds: dict[int, dict[str, LabelRow]] = {}
    for path in labels_dir.iterdir():
        match = _ROUND_FILE.fullmatch(path.name)
        if match:
            rounds[int(match.group(1))] = read_labels(path)
    return rounds


def flag(
    labeller: Mapping[str, LabelRow], round_rows: Mapping[str, LabelRow], round_: int
) -> list[Disagreement]:
    """An undecided entry for each ticket in the round whose labels differ, in id order."""
    entries: list[Disagreement] = []
    for id_ in sorted(round_rows.keys() & labeller.keys()):
        mine, theirs = labeller[id_].labels, round_rows[id_].labels
        differs = differences(mine, theirs)
        if differs:
            entries.append(
                Disagreement(
                    id=id_,
                    round=round_,
                    differs=differs,
                    labeller=mine,
                    second_pass=theirs,
                    decision="",
                    reason="",
                )
            )
    return entries


def recheck_problems(
    labeller: Mapping[str, LabelRow],
    rounds: Mapping[int, Mapping[str, LabelRow]],
    log: Sequence[Disagreement],
) -> list[str]:
    """Every way the log fails to show that each difference was re-checked (plan P3-D12)."""
    problems: list[str] = []
    seen: set[tuple[str, int]] = set()
    latest_entry: dict[str, Disagreement] = {}
    for entry in log:
        where = f"{entry.id}: round {entry.round}:"
        key = (entry.id, entry.round)
        if key in seen:
            problems.append(f"{where} logged twice")
        seen.add(key)
        if entry.id not in latest_entry or entry.round >= latest_entry[entry.id].round:
            latest_entry[entry.id] = entry
        if not entry.decision:
            problems.append(f"{where} no decision")
        if not entry.reason.strip():
            problems.append(f"{where} no reason")
        if entry.differs != differences(entry.labeller, entry.second_pass):
            problems.append(f"{where} differs does not match the two sets of labels logged")
        round_rows = rounds.get(entry.round)
        if round_rows is None:
            problems.append(f"{where} no second-pass round {entry.round}")
        elif entry.id not in round_rows:
            problems.append(f"{where} no such ticket in round {entry.round}")
        elif round_rows[entry.id].labels != entry.second_pass:
            problems.append(f"{where} the second pass's labels logged differ from the round file")
        if entry.decision == "rewritten" and not any(
            n > entry.round and entry.id in rows for n, rows in rounds.items()
        ):
            problems.append(f"{where} rewritten, but no later round labels the ticket again")
    for id_, entry in latest_entry.items():
        row = labeller.get(id_)
        if row is None:
            continue
        unchanged = not differences(row.labels, entry.labeller)
        if entry.decision == "kept" and not unchanged:
            problems.append(f"{id_}: round {entry.round}: kept, but the labels have changed since")
        if entry.decision == "changed" and unchanged:
            problems.append(
                f"{id_}: round {entry.round}: changed, but the labels are the ones logged"
            )
    for id_, row in sorted(labeller.items()):
        held = [n for n, rows in rounds.items() if id_ in rows]
        if not held:
            continue
        latest = max(held)
        if differences(row.labels, rounds[latest][id_].labels) and (id_, latest) not in {
            (e.id, e.round) for e in log if e.decision in ("kept", "changed")
        }:
            problems.append(
                f"{id_}: round {latest}: differs from the second pass, "
                "with no kept or changed decision logged"
            )
    return problems


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m evals.labels", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    flag_parser = commands.add_parser(
        "flag", help="log an undecided entry for each ticket a round disagrees on"
    )
    flag_parser.add_argument("--round", type=int, required=True, dest="round_")
    args = parser.parse_args(argv)
    round_: int = args.round_
    log_path = REPO / LOG
    log = read_disagreements(log_path)
    if any(entry.round == round_ for entry in log):
        print(f"round {round_} is already logged in {LOG}", file=sys.stderr)
        return 1
    round_path = REPO / LABELS_DIR / round_file(round_)
    if not round_path.exists():
        print(f"no second-pass labels for round {round_}: {round_path}", file=sys.stderr)
        return 1
    round_rows = read_labels(round_path)
    new = flag(read_labels(REPO / LABELLER), round_rows, round_)
    write_disagreements(log_path, [*log, *new])
    print(f"flagged {len(new)} of {len(round_rows)} tickets in round {round_}")
    return 0


if __name__ == "__main__":  # pragma: no cover - the command-line entry point; main() is tested
    sys.exit(main())
