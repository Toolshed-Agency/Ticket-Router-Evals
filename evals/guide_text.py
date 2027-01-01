"""Copying the labelling guide's own words into a prompt (P5-D9, P5-D20), for `evals.v2_prompt`
and `evals.v3_prompt`. A passage is found by its opening words; one that is missing, renamed or
repeated is an error, never a silent gap in a prompt.
"""

from collections.abc import Iterable, Mapping, Sequence
from enum import StrEnum
from itertools import takewhile
from pathlib import Path
from typing import Final

GUIDE: Final = Path("docs/labeling-guide.md")


def plain(markdown: str) -> str:
    return markdown.replace("`", "").replace("*", "").strip()


def only_line(lines: Sequence[str], start: str) -> int:
    """Where the one line that starts with `start` is."""
    found = [i for i, line in enumerate(lines) if line.startswith(start)]
    if len(found) != 1:
        raise ValueError(f"{GUIDE.as_posix()}: {start!r} opens {len(found)} lines, not one")
    return found[0]


def rows_below(lines: Sequence[str], header: str) -> list[str]:
    """The rows of the table with this header line."""
    below = lines[only_line(lines, header) + 2 :]
    return list(takewhile(lambda line: line.startswith("|"), below))


def table(lines: Sequence[str], header: str, values: type[StrEnum]) -> dict[str, list[str]]:
    """The other cells of each row, by its first cell, which must be exactly the enum's values."""
    rows: dict[str, list[str]] = {}
    for line in rows_below(lines, header):
        first, *rest = (plain(cell) for cell in line.strip().strip("|").split(" | "))
        if first in rows:
            raise ValueError(f"{GUIDE.as_posix()}: the table {header!r} repeats the row {first!r}")
        rows[first] = rest
    if set(rows) != set(values):
        raise ValueError(f"{GUIDE.as_posix()}: the table {header!r} has rows {sorted(rows)}")
    return rows


def until(lines: Iterable[str], *starts: str) -> list[str]:
    """The lines before the first that starts with one of `starts`."""
    return list(takewhile(lambda line: not line.startswith(starts), lines))


def rule(lines: Sequence[str], start: str) -> str:
    """A rule, from its opening words to the next line that opens with bold text or a heading."""
    first = only_line(lines, start)
    return plain("\n".join([lines[first], *until(lines[first + 1 :], "**", "#")]))


def write_or_check(root: Path, rendered: Mapping[Path, str], module: str, *, check: bool) -> int:
    """Write each file that differs from its text, or with `check` only name it. 1 if any was
    named."""
    stale = False
    for relative, text in rendered.items():
        path = root / relative
        if path.is_file() and path.read_text(encoding="utf-8") == text:
            continue
        if check:
            print(f"{relative.as_posix()}: stale; run python -m {module}")
            stale = True
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8", newline="\n")
    return int(stale)
