"""The drafts a person grades and the sheet they are graded in (phase 6 plan, Task 5; P6-D11 and
P6-D12)."""

import csv
import io
from collections import Counter
from pathlib import Path

import pytest

from evals import calibration
from evals.calibration import (
    AI_LABELS,
    KEY,
    RUNS,
    SHEET,
    CalibrationError,
    load_dev,
    main,
    picks,
    read_grades,
    sheet_rows,
)
from evals.judge import CRITERIA
from harness.results import read_results
from router.schema import RouterOutput
from tests import REPO_ROOT

DEV = load_dev(REPO_ROOT)
PICKS = picks(DEV)
ROWS = sheet_rows(REPO_ROOT, DEV, PICKS)


def test_the_mix() -> None:
    assert len({p.ticket_id for p in PICKS}) == len(PICKS) == 40
    assert Counter(p.router for p in PICKS) == {"v1": 13, "v2": 13, "v3": 14}
    gold = [DEV[p.ticket_id] for p in PICKS]
    assert Counter(r.gold.language.value for r in gold) == {
        "en": 12,
        "roman_ur": 12,
        "mixed": 8,
        "ur": 8,
    }
    slices = Counter(r.meta.slice for r in gold if r.meta is not None)
    assert len(slices) == 7
    assert min(slices.values()) >= 3
    # Every version is graded in every language, so neither stands in for the other.
    assert len({(DEV[p.ticket_id].gold.language, p.router) for p in PICKS}) == 12


def test_the_picks_are_fixed() -> None:
    assert picks(dict(reversed(DEV.items()))) == PICKS  # the input order does not matter
    assert [p.draft for p in PICKS] == [f"D{n:02d}" for n in range(1, 41)]
    first = [p.router for p in PICKS[:14]]
    assert len(set(first)) == 3  # shuffled, so a draft's number says nothing of its version


def test_the_fewshot_tickets_are_never_picked() -> None:
    assert DEV.keys() == {t.ticket_id for t in read_results(REPO_ROOT / RUNS["v3"]).tickets}


def test_a_row_holds_the_ticket_the_draft_and_gold() -> None:
    drafts = {
        name: {t.ticket_id: t.output for t in read_results(REPO_ROOT / path).tickets}
        for name, path in RUNS.items()
    }
    for pick, row in zip(PICKS, ROWS, strict=True):
        record = DEV[pick.ticket_id]
        output = RouterOutput.model_validate(drafts[pick.router][pick.ticket_id])
        assert row["draft"] == pick.draft
        assert row["reply"] == output.draft_reply
        assert (row["subject"], row["ticket"]) == (record.input.subject, record.input.body)
        assert (row["team"], row["urgency"], row["language"]) == (
            record.gold.team.value,
            record.gold.urgency.value,
            record.gold.language.value,
        )
        assert all(row[c] == row[f"{c}_reason"] == "" for c in CRITERIA)


def test_the_sheet_never_names_the_version_or_the_ticket() -> None:
    columns = set(ROWS[0])
    assert not columns & {"router", "version", "ticket_id", "run", "slice"}
    for pick, row in zip(PICKS, ROWS, strict=True):
        assert pick.ticket_id not in " ".join(row.values())
        # A cell a spreadsheet would read as a formula would not show its text.
        assert not [v for v in row.values() if v.startswith(("=", "+", "-", "@"))]


@pytest.fixture
def repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """The real data, with the sheet and the key written to a folder of their own."""
    monkeypatch.setattr(calibration, "SHEET", tmp_path / "sheet.csv")
    monkeypatch.setattr(calibration, "KEY", tmp_path / "key.csv")
    return tmp_path


def test_sheet_writes_both_files_once(repo: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["sheet"]) == 0
    raw = (repo / "sheet.csv").read_bytes()
    assert raw.startswith(b"\xef\xbb\xbf")  # without it, Excel shows Urdu as noise
    assert list(csv.DictReader(io.StringIO(raw.decode("utf-8-sig"), newline=""))) == ROWS
    key = (repo / "key.csv").read_text(encoding="utf-8").splitlines()
    assert key[0] == "draft,ticket_id,router"
    assert len(key) == 41

    (repo / "sheet.csv").write_bytes(raw + b"graded")
    assert main(["sheet"]) == 1  # never over someone's grades
    assert (repo / "sheet.csv").read_bytes() == raw + b"graded"
    assert "already exists" in capsys.readouterr().err


def graded(
    rows: list[dict[str, str]] | None = None, encoding: str = "utf-8-sig", delimiter: str = ","
) -> bytes:
    """The sheet with every criterion passed, saved as a spreadsheet saves it."""
    filled = [{**r, **{c: r[c] or "pass" for c in CRITERIA}} for r in rows or ROWS]
    out = io.StringIO()
    writer = csv.DictWriter(out, list(ROWS[0]), lineterminator="\r\n", delimiter=delimiter)
    writer.writeheader()
    writer.writerows(filled)
    return out.getvalue().encode(encoding)


def changed(number: int, **cells: str) -> list[dict[str, str]]:
    return [{**r, **cells} if r["draft"] == f"D{number:02d}" else r for r in ROWS]


@pytest.mark.parametrize("delimiter", [",", ";"])
def test_grades_are_read(delimiter: str) -> None:
    rows = changed(
        2, appropriate_tone=" FAIL ", appropriate_tone_reason=" Curt. ", follows_policy="Pass"
    )
    grades = read_grades(graded(rows, delimiter=delimiter), ROWS)
    assert list(grades) == [r["draft"] for r in ROWS]
    assert [(v.criterion, v.passed) for v in grades["D02"]] == [
        (c, c != "appropriate_tone") for c in CRITERIA
    ]
    assert grades["D02"][3].reason == "Curt."


def test_a_moved_row_keeps_its_grades() -> None:
    rows = list(reversed(changed(2, follows_policy="fail", follows_policy_reason="Wrong time.")))
    grades = read_grades(graded(rows), ROWS)
    assert [d for d, verdicts in grades.items() if not verdicts[0].passed] == ["D02"]


@pytest.mark.parametrize(
    ("data", "said"),
    [
        (graded(changed(3, follows_policy="maybe")), "D03 follows_policy: 'maybe'"),
        (graded(changed(3, follows_policy="fail")), "D03 follows_policy: a fail needs a reason"),
        (graded(changed(3, reply="Another reply.")), "D03: the reply is not the one"),
        (graded(changed(3, ticket="??? ???")), "D03: the ticket is not the one"),
        (graded(ROWS[:-1]), "D40: not in the sheet"),
        (graded([*ROWS, ROWS[0]]), "D01: in the sheet more than once"),
        (graded(changed(3, draft="D99")), "D99: not one of the drafts"),
        (graded(encoding="utf-16"), "CSV UTF-8"),
        (b"a,b\n1,2\n", "columns"),
    ],
)
def test_a_wrong_sheet_is_refused(data: bytes, said: str) -> None:
    with pytest.raises(CalibrationError) as caught:
        read_grades(data, ROWS)
    assert said in str(caught.value)


def test_check_says_what_is_left(repo: Path, capsys: pytest.CaptureFixture[str]) -> None:
    main(["sheet"])
    sheet = repo / "sheet.csv"
    rows = [*changed(1, **dict.fromkeys(CRITERIA, "pass"))]
    out = io.StringIO()
    writer = csv.DictWriter(out, list(rows[0]))
    writer.writeheader()
    writer.writerows(rows)
    sheet.write_bytes(out.getvalue().encode("utf-8-sig"))
    capsys.readouterr()
    assert main(["check"]) == 1
    assert "1 of 40 drafts graded" in capsys.readouterr().err

    sheet.write_bytes(graded())
    assert main(["check"]) == 0
    assert "40 of 40 drafts graded" in capsys.readouterr().out


def test_check_without_a_sheet(repo: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["check"]) == 1
    assert "sheet.csv" in capsys.readouterr().err


def test_the_committed_files_are_these_picks() -> None:
    # Whatever was graded, the ticket, the reply and the key are still the ones the code picked.
    with (REPO_ROOT / KEY).open(encoding="utf-8", newline="") as f:
        assert [(r["draft"], r["ticket_id"], r["router"]) for r in csv.DictReader(f)] == [
            (p.draft, p.ticket_id, p.router) for p in PICKS
        ]
    calibration.check_unchanged((REPO_ROOT / SHEET).read_bytes(), ROWS)


def test_the_ai_labels_are_complete_and_say_what_they_are() -> None:
    # P6-D17: a model made them, and no person graded them. Every row says so.
    data = (REPO_ROOT / AI_LABELS).read_bytes()
    assert len(read_grades(data, ROWS)) == 40
    made_by = {r["labelled_by"] for r in csv.DictReader(io.StringIO(data.decode("utf-8-sig")))}
    assert made_by == {"AI (claude-opus-5-6)"}
