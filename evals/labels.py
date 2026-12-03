"""The label files in `data/labels/` (plan P3-D10b), and how two sets of labels are compared.

One CSV row per ticket: `id,team,urgency,escalate,language,issues,note`. `escalate` is `yes` or
`no`; issues are joined by ` | `, which never occurs inside an issue. The proposed labels, the
labeller's (gold until the freeze) and each round of the second pass share this format.
"""

import csv
import io
import re
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Final

from pydantic import ValidationError

from evals.dataset import GoldLabels

HEADER: Final = ("id", "team", "urgency", "escalate", "language", "issues", "note")
# The labels a re-check compares (spec D12): never the issues' wording, only how many there are.
COMPARED: Final = ("team", "urgency", "escalate_to_human", "language", "issue_count")
ISSUE_SEPARATOR: Final = " | "

_ID: Final = re.compile(r"LDG-[0-9]{4}")  # [0-9]: \d would also match non-ASCII digits
_YES_NO: Final = {"yes": True, "no": False}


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
