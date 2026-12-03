"""The label files in `data/labels/` (plan P3-D10b) and how two sets of labels are compared."""

from pathlib import Path

import pytest

from evals.dataset import GoldLabels
from evals.labels import (
    COMPARED,
    HEADER,
    LabelRow,
    LabelsError,
    differences,
    read_labels,
    write_labels,
)
from router.schema import Language, Team, Urgency

HEAD = "id,team,urgency,escalate,language,issues,note\n"
URDU_NOTE = bytes.fromhex("d986d988d9b9").decode()  # an Urdu word


def _write(tmp_path: Path, text: str) -> Path:
    path = tmp_path / "labels.csv"
    path.write_bytes(text.encode())
    return path


def test_header() -> None:
    assert ",".join(HEADER) + "\n" == HEAD
    assert COMPARED == ("team", "urgency", "escalate_to_human", "language", "issue_count")


def test_read_labels(tmp_path: Path) -> None:
    text = (
        HEAD
        + f'LDG-0002,billing,P2,yes,roman_ur,a | b,"two, ""quoted"" {URDU_NOTE}"\n'
        + "LDG-0001,other,P4,no,en,just one,\n"
    )
    rows = read_labels(_write(tmp_path, text))
    assert list(rows) == ["LDG-0002", "LDG-0001"]  # file order
    assert rows["LDG-0002"] == LabelRow(
        id="LDG-0002",
        labels=GoldLabels(
            team=Team.BILLING,
            urgency=Urgency.P2,
            escalate_to_human=True,
            issues=["a", "b"],
            language=Language.ROMAN_UR,
        ),
        note=f'two, "quoted" {URDU_NOTE}',
    )
    assert rows["LDG-0001"].labels.escalate_to_human is False
    assert rows["LDG-0001"].note == ""


GOOD_ROW = "LDG-0001,billing,P2,no,en,a | b,\n"


@pytest.mark.parametrize(
    ("text", "line"),
    [
        ("id,team,urgency,language,escalate,issues,note\n" + GOOD_ROW, 1),
        ("", 1),
        (HEAD + GOOD_ROW + "LDG-0002,Billing,P2,no,en,a,\n", 3),
        (HEAD + "LDG-0001,billing,P5,no,en,a,\n", 2),
        (HEAD + "LDG-0001,billing,P2,true,en,a,\n", 2),
        (HEAD + "LDG-0001,billing,P2,no,english,a,\n", 2),
        (HEAD + "LDG-0001,billing,P2,no,en,,\n", 2),
        (HEAD + "LDG-0001,billing,P2,no,en,a |  | b,\n", 2),
        (HEAD + GOOD_ROW + GOOD_ROW, 3),
        (HEAD + "S001,billing,P2,no,en,a,\n", 2),
        (HEAD + "LDG-0001,billing,P2,no,en,a\n", 2),
        (HEAD + "LDG-0001,billing,P2,no,en,a,,extra\n", 2),
        (
            HEAD
            + 'LDG-0001,billing,P2,no,en,a,"a note\nover two lines"\n'
            + "S002,x,P2,no,en,a,\n",
            4,
        ),
    ],
    ids=[
        "header in another order",
        "empty file",
        "team capitalised",
        "unknown urgency",
        "escalate true",
        "unknown language",
        "empty issues",
        "an empty issue between two",
        "repeated id",
        "scenario id",
        "too few fields",
        "too many fields",
        "line counted after a quoted newline",
    ],
)
def test_bad_rows_name_the_line(tmp_path: Path, text: str, line: int) -> None:
    with pytest.raises(LabelsError, match=rf"^.*labels\.csv:{line}: "):
        read_labels(_write(tmp_path, text))


def test_a_legacy_encoding_is_reported(tmp_path: Path) -> None:
    path = tmp_path / "labels.csv"
    path.write_bytes(HEAD.encode() + "LDG-0001,billing,P2,no,en,café,\n".encode("cp1252"))
    with pytest.raises(LabelsError, match="UTF-8"):
        read_labels(path)


def test_a_byte_order_mark_and_crlf_are_tolerated(tmp_path: Path) -> None:
    text = HEAD + GOOD_ROW + 'LDG-0002,sales,P4,no,mixed,c,"a, b"\n'
    plain = read_labels(_write(tmp_path, text))
    path = tmp_path / "excel.csv"
    path.write_bytes(b"\xef\xbb\xbf" + text.replace("\n", "\r\n").encode())
    assert read_labels(path) == plain


def _row(id_: str, issues: list[str], note: str = "", **changes: object) -> LabelRow:
    labels = {
        "team": Team.TECHNICAL,
        "urgency": Urgency.P3,
        "escalate_to_human": False,
        "issues": issues,
        "language": Language.EN,
        **changes,
    }
    return LabelRow(id=id_, labels=GoldLabels.model_validate(labels), note=note)


def test_write_then_read(tmp_path: Path) -> None:
    rows = [
        _row("LDG-0003", ['says "hi", twice', "b"], note='a, "b"\nc'),
        _row("LDG-0001", ["one"], escalate_to_human=True, urgency=Urgency.P1),
        _row("LDG-0002", [URDU_NOTE], note=URDU_NOTE, language=Language.UR),
    ]
    path = tmp_path / "out.csv"
    write_labels(path, rows)
    data = path.read_bytes()
    assert b"\r" not in data
    assert not data.startswith(b"\xef\xbb\xbf")
    assert data.startswith(HEAD.encode())
    read = read_labels(path)
    assert list(read) == ["LDG-0001", "LDG-0002", "LDG-0003"]
    assert sorted(rows, key=lambda r: r.id) == list(read.values())


def test_write_refuses_an_issue_holding_the_separator(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="LDG-0001"):
        write_labels(tmp_path / "out.csv", [_row("LDG-0001", ["a | b"])])


BASE = _row("LDG-0001", ["x", "y"]).labels


@pytest.mark.parametrize(
    ("changes", "expected"),
    [
        ({}, []),
        ({"issues": ["other wording", "and more"]}, []),
        ({"team": Team.BILLING}, ["team"]),
        ({"urgency": Urgency.P4}, ["urgency"]),
        ({"escalate_to_human": True}, ["escalate_to_human"]),
        ({"language": Language.MIXED}, ["language"]),
        ({"issues": ["x"]}, ["issue_count"]),
        (
            {
                "team": Team.SALES,
                "urgency": Urgency.P1,
                "escalate_to_human": True,
                "language": Language.UR,
                "issues": ["x", "y", "z"],
            },
            list(COMPARED),
        ),
    ],
    ids=["equal", "reworded", "team", "urgency", "escalate", "language", "count", "all five"],
)
def test_differences(changes: dict[str, object], expected: list[str]) -> None:
    other = BASE.model_copy(update=changes)
    assert differences(BASE, other) == expected
    assert differences(other, BASE) == expected
