"""The label files in `data/labels/` (plan P3-D10b), how two sets of labels are compared, and the
re-check log (plan P3-D10c and P3-D12)."""

from pathlib import Path

import pytest
from pydantic import ValidationError

from evals import labels
from evals.dataset import GoldLabels
from evals.labels import (
    COMPARED,
    HEADER,
    Disagreement,
    LabelRow,
    LabelsError,
    differences,
    flag,
    main,
    read_disagreements,
    read_labels,
    read_rounds,
    recheck_problems,
    write_disagreements,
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


# The re-check log (plan Task 7, P3-D12).

LABELLER = {
    "LDG-0001": _row("LDG-0001", ["a"]),
    "LDG-0002": _row("LDG-0002", ["a", "b"], team=Team.BILLING),
    "LDG-0003": _row("LDG-0003", ["a"], urgency=Urgency.P2),
}
ROUND_1 = {
    "LDG-0001": _row("LDG-0001", ["other words"]),  # agrees: wording is never compared
    "LDG-0002": _row("LDG-0002", ["a"], team=Team.REFUNDS),
    "LDG-0003": _row("LDG-0003", ["a"], urgency=Urgency.P1, escalate_to_human=True),
}
ROUND_2 = {"LDG-0002": ROUND_1["LDG-0002"]}  # LDG-0002 rewritten after round 1, labelled again


def test_flag() -> None:
    entries = flag(LABELLER, ROUND_1, 1)
    assert [e.id for e in entries] == ["LDG-0002", "LDG-0003"]
    second, third = entries
    assert second == Disagreement(
        id="LDG-0002",
        round=1,
        differs=["team", "issue_count"],
        labeller=LABELLER["LDG-0002"].labels,
        second_pass=ROUND_1["LDG-0002"].labels,
        decision="",
        reason="",
    )
    assert third.differs == ["urgency", "escalate_to_human"]


def test_disagreement_rejects_unknown_fields_and_values() -> None:
    entry = flag(LABELLER, ROUND_1, 1)[0].model_dump()
    for change in ({"extra": 1}, {"decision": "dropped"}, {"round": 0}):
        with pytest.raises(ValidationError):
            Disagreement.model_validate(entry | change)


def test_disagreements_round_trip(tmp_path: Path) -> None:
    path = tmp_path / "disagreements.jsonl"
    assert read_disagreements(path) == []
    entries = [
        e.model_copy(update={"decision": "kept", "reason": f"{URDU_NOTE}, the guide says so"})
        for e in flag(LABELLER, ROUND_1, 1)
    ]
    write_disagreements(path, entries)
    data = path.read_bytes()
    assert b"\r" not in data
    assert URDU_NOTE.encode() in data  # written as text, not \u escapes
    assert len(data.splitlines()) == 2
    assert read_disagreements(path) == entries


@pytest.mark.parametrize(
    "text",
    ["{not json}\n", '{"id": "LDG-0001"}\n', "\n"],
    ids=["not JSON", "missing fields", "blank line"],
)
def test_a_bad_log_line_is_named(tmp_path: Path, text: str) -> None:
    path = tmp_path / "disagreements.jsonl"
    good = flag(LABELLER, ROUND_1, 1)[0].model_dump_json() + "\n"
    path.write_text(good + text, encoding="utf-8")
    with pytest.raises(LabelsError, match=r"disagreements\.jsonl:2: "):
        read_disagreements(path)


def test_read_rounds(tmp_path: Path) -> None:
    assert read_rounds(tmp_path) == {}
    write_labels(tmp_path / "second-pass-r1.csv", ROUND_1.values())
    write_labels(tmp_path / "second-pass-r12.csv", [ROUND_1["LDG-0002"]])
    write_labels(tmp_path / "labeller.csv", LABELLER.values())
    write_labels(tmp_path / "second-pass-r1-old.csv", LABELLER.values())
    rounds = read_rounds(tmp_path)
    assert sorted(rounds) == [1, 12]
    assert rounds[1] == dict(sorted(ROUND_1.items()))
    assert list(rounds[12]) == ["LDG-0002"]


def _decided(decision: str, reason: str = "re-read; the guide gives it") -> list[Disagreement]:
    return [
        e.model_copy(update={"decision": decision, "reason": reason})
        for e in flag(LABELLER, ROUND_1, 1)
    ]


def _changed_labeller() -> dict[str, LabelRow]:
    """The labeller took the second pass's labels on both flagged tickets."""
    return LABELLER | {"LDG-0002": ROUND_1["LDG-0002"], "LDG-0003": ROUND_1["LDG-0003"]}


def _with(entries: list[Disagreement], index: int, **update: object) -> list[Disagreement]:
    entries = list(entries)
    entries[index] = entries[index].model_copy(update=update)
    return entries


@pytest.mark.parametrize(
    ("labeller", "rounds", "log", "problem"),
    [
        (LABELLER, {1: ROUND_1}, _decided("kept"), None),
        (_changed_labeller(), {1: ROUND_1}, _decided("changed"), None),
        (
            LABELLER,
            {1: ROUND_1, 2: ROUND_2},
            [
                *[
                    e.model_copy(update={"decision": "kept", "reason": "again"})
                    for e in flag(LABELLER, ROUND_2, 2)
                ],
                *_decided("kept"),
            ],
            None,
        ),
        (LABELLER, {1: ROUND_1}, flag(LABELLER, ROUND_1, 1), "LDG-0002: round 1: no decision"),
        (LABELLER, {1: ROUND_1}, _decided("kept", reason=" "), "LDG-0002: round 1: no reason"),
        (
            LABELLER,
            {1: ROUND_1},
            _with(_decided("kept"), 0, differs=["team"]),
            "LDG-0002: round 1: differs",
        ),
        (
            LABELLER,
            {1: ROUND_1},
            _with(_decided("kept"), 0, second_pass=LABELLER["LDG-0002"].labels),
            "LDG-0002: round 1: the second pass's labels",
        ),
        (LABELLER, {1: ROUND_1}, _decided("kept")[1:], "LDG-0002: round 1: differs from"),
        (LABELLER, {1: ROUND_1, 2: ROUND_2}, _decided("kept"), "LDG-0002: round 2: differs from"),
        (
            _changed_labeller(),
            {1: ROUND_1},
            _decided("kept"),
            "LDG-0002: round 1: kept, but the labels",
        ),
        (LABELLER, {1: ROUND_1}, _decided("changed"), "LDG-0002: round 1: changed, but the labels"),
        (
            LABELLER,
            {1: ROUND_1},
            _with(_decided("kept"), 0, decision="rewritten"),
            "LDG-0002: round 1: rewritten",
        ),
        (
            LABELLER | {"LDG-0002": ROUND_1["LDG-0002"]},
            {1: ROUND_1, 2: ROUND_2},
            _with(_decided("kept"), 0, decision="rewritten"),
            None,
        ),
        (
            LABELLER,
            {1: ROUND_1},
            _decided("kept") + _decided("kept")[:1],
            "LDG-0002: round 1: logged twice",
        ),
        (LABELLER, {1: ROUND_1}, _with(_decided("kept"), 0, round=3), "LDG-0002: round 3: no"),
        (
            LABELLER,
            {1: ROUND_1},
            [*_decided("kept"), _decided("kept")[0].model_copy(update={"id": "LDG-0009"})],
            "LDG-0009: round 1: no",
        ),
    ],
    ids=[
        "kept, valid",
        "changed, valid",
        "kept in two rounds, logged out of order",
        "undecided",
        "empty reason",
        "differs not matching the snapshots",
        "snapshot not matching the round file",
        "a difference with no entry",
        "a difference with no entry for the latest round",
        "kept but changed since",
        "changed but unchanged",
        "rewritten with no later round",
        "rewritten, then agreed in a later round",
        "an entry logged twice",
        "an entry for a round that does not exist",
        "an entry for a ticket the round does not hold",
    ],
)
def test_recheck_problems(
    labeller: dict[str, LabelRow],
    rounds: dict[int, dict[str, LabelRow]],
    log: list[Disagreement],
    problem: str | None,
) -> None:
    problems = recheck_problems(labeller, rounds, log)
    if problem is None:
        assert problems == []
    else:
        assert any(p.startswith(problem) for p in problems), problems


def _labels_repo(tmp_path: Path) -> Path:
    (tmp_path / labels.LABELS_DIR).mkdir(parents=True)
    write_labels(tmp_path / labels.LABELLER, LABELLER.values())
    write_labels(tmp_path / labels.LABELS_DIR / "second-pass-r1.csv", ROUND_1.values())
    return tmp_path


def test_main_flag(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(labels, "REPO", _labels_repo(tmp_path))
    assert main(["flag", "--round", "1"]) == 0
    assert "flagged 2 of 3 tickets" in capsys.readouterr().out
    assert read_disagreements(tmp_path / labels.LOG) == flag(LABELLER, ROUND_1, 1)


def test_flag_refuses_a_round_twice(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(labels, "REPO", _labels_repo(tmp_path))
    assert main(["flag", "--round", "1"]) == 0
    before = (tmp_path / labels.LOG).read_bytes()
    assert main(["flag", "--round", "1"]) == 1
    assert "round 1 is already logged" in capsys.readouterr().err
    assert (tmp_path / labels.LOG).read_bytes() == before


def test_flag_needs_the_round_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(labels, "REPO", _labels_repo(tmp_path))
    assert main(["flag", "--round", "2"]) == 1
    assert "second-pass-r2.csv" in capsys.readouterr().err
    assert not (tmp_path / labels.LOG).exists()
