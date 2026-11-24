"""Properties of the ticket loader on generated files (plan M2-D6). It reads every gold label."""

import json
import tempfile
from collections.abc import Generator
from contextlib import contextmanager, suppress
from pathlib import Path
from typing import Any

import pytest
from hypothesis import example, given, settings
from hypothesis import strategies as st

from evals.dataset import DatasetError, TicketRecord, load_tickets
from tests.test_dataset import record

BOM = b"\xef\xbb\xbf"

# Any text, including quotes, non-ASCII, U+2028 and "\r"; a body needs one non-space character.
# Lone surrogates (category Cs) are not text a UTF-8 file can hold, so they are left out here;
# the escaped form is pinned as an example of test_only_dataset_errors_escape.
any_text = st.text(alphabet=st.characters(exclude_categories=["Cs"]), max_size=40)
bodies = st.tuples(any_text, any_text).map(lambda parts: f"{parts[0]}x{parts[1]}")


@st.composite
def records(draw: st.DrawFn, min_size: int = 0) -> list[dict[str, Any]]:
    count = draw(st.integers(min_value=min_size, max_value=5))
    drawn = []
    for number in range(count):
        base = record(id=f"LDG-{number:04d}")
        base["input"] = base["input"] | {"subject": draw(any_text), "body": draw(bodies)}
        drawn.append(base)
    return drawn


@contextmanager
def ticket_file(content: bytes) -> Generator[Path]:
    # A fresh directory per example: pytest's tmp_path is shared by every example of a test.
    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory) / "tickets.jsonl"
        path.write_bytes(content)
        yield path


@settings(deadline=None)
@given(
    rows=records(),
    ensure_ascii=st.booleans(),
    newline=st.sampled_from(["\n", "\r\n"]),
    bom=st.booleans(),
    trailing_blank_lines=st.integers(min_value=0, max_value=3),
)
def test_round_trip(
    rows: list[dict[str, Any]],
    ensure_ascii: bool,
    newline: str,
    bom: bool,
    trailing_blank_lines: int,
) -> None:
    lines = [json.dumps(row, ensure_ascii=ensure_ascii) for row in rows]
    text = "".join(line + newline for line in lines) + newline * trailing_blank_lines
    with ticket_file((BOM if bom else b"") + text.encode("utf-8")) as path:
        assert load_tickets(path) == [TicketRecord.model_validate(row) for row in rows]


@settings(deadline=None)
@given(
    rows=records(),
    bad=st.sampled_from(["{not json", "nope", '{"id": ', "[1, 2"]),
    data=st.data(),
)
def test_a_bad_line_is_named(rows: list[dict[str, Any]], bad: str, data: st.DataObject) -> None:
    lines = [json.dumps(row) for row in rows]
    position = data.draw(st.integers(min_value=0, max_value=len(lines)))
    lines.insert(position, bad)
    content = "\n".join(lines).encode("utf-8")
    with ticket_file(content) as path, pytest.raises(DatasetError, match=f":{position + 1}:"):
        load_tickets(path)


@settings(deadline=None)
@given(content=st.binary())
# A JSON escape for a lone surrogate parses to a str that is not valid Unicode text.
@example(content=json.dumps(record(input=record()["input"] | {"body": "x\ud800"})).encode())
def test_only_dataset_errors_escape(content: bytes) -> None:
    with ticket_file(content) as path, suppress(DatasetError):
        load_tickets(path)
