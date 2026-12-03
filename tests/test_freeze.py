"""The check before the freeze (plan Task 5): every problem in the tickets and labels, by ticket."""

from collections.abc import Callable
from dataclasses import replace
from pathlib import Path

import pytest

from evals import freeze
from evals.dataset import GoldLabels
from evals.freeze import check, main
from evals.labels import LabelRow, flag, read_labels, write_disagreements, write_labels
from evals.sources import read_tickets, render_tickets
from router.schema import Channel, Urgency
from tests.dataset_fixture import write_repo


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    write_repo(tmp_path)
    return tmp_path


def test_check_passes_on_the_fixture(repo: Path) -> None:
    assert check(repo) == []


def _edit_ticket(root: Path, id_: str, **changes: object) -> None:
    path = root / freeze.TICKETS
    drafted_by, tickets = read_tickets(path)
    tickets = [replace(t, **changes) if t.id == id_ else t for t in tickets]  # type: ignore[arg-type]
    path.write_text(render_tickets(drafted_by, tickets), encoding="utf-8", newline="\n")


def _drop_ticket(root: Path, id_: str) -> None:
    path = root / freeze.TICKETS
    drafted_by, tickets = read_tickets(path)
    path.write_text(
        render_tickets(drafted_by, [t for t in tickets if t.id != id_]),
        encoding="utf-8",
        newline="\n",
    )


def _add_ticket(root: Path, new_id: str) -> None:
    path = root / freeze.TICKETS
    drafted_by, tickets = read_tickets(path)
    tickets.append(replace(tickets[0], id=new_id))
    path.write_text(render_tickets(drafted_by, tickets), encoding="utf-8", newline="\n")


def _edit_labels(root: Path, edit: Callable[[dict[str, LabelRow]], None]) -> None:
    path = root / freeze.LABELLER
    rows = read_labels(path)
    edit(rows)
    write_labels(path, rows.values())


def _relabel(id_: str, **changes: object) -> Callable[[dict[str, LabelRow]], None]:
    def edit(rows: dict[str, LabelRow]) -> None:
        labels = GoldLabels.model_validate(rows[id_].labels.model_dump() | changes)
        rows[id_] = replace(rows[id_], labels=labels)

    return edit


def _body_with(char: str) -> Callable[[Path], None]:
    return lambda root: _edit_ticket(root, "LDG-0002", body=f"Body of{char} ticket 2.")


def _add_label_row(rows: dict[str, LabelRow]) -> None:
    rows["LDG-0201"] = replace(rows["LDG-0001"], id="LDG-0201")


def _drop_label_row(rows: dict[str, LabelRow]) -> None:
    del rows["LDG-0007"]


def _break_file(name: Path, text: str) -> Callable[[Path], None]:
    def edit(root: Path) -> None:
        (root / name).write_text(text, encoding="utf-8")

    return edit


# In allocate()'s order, routine tickets are S001 to S100 (S003 is chat), P1 ones S141 to S160.
@pytest.mark.parametrize(
    ("edit", "id_"),
    [
        (lambda root: _edit_ticket(root, "LDG-0003", channel=Channel.EMAIL), "LDG-0003"),
        (lambda root: _edit_ticket(root, "LDG-0004", prior_tickets_7d=9), "LDG-0004"),
        (lambda root: _edit_labels(root, _drop_label_row), "LDG-0007"),
        (lambda root: _edit_labels(root, _add_label_row), "LDG-0201"),
        (lambda root: _drop_ticket(root, "LDG-0008"), "LDG-0008"),
        (lambda root: _add_ticket(root, "LDG-0201"), "LDG-0201"),
        (
            lambda root: _edit_labels(
                root, _relabel("LDG-0141", urgency=Urgency.P1, escalate_to_human=False)
            ),
            "LDG-0141",
        ),
        (lambda root: _edit_labels(root, _relabel("LDG-0009", issues=["a", "b"])), "LDG-0009"),
        (_body_with(chr(0xFEFF)), "LDG-0002"),
        (_body_with(chr(0x2028)), "LDG-0002"),
        (
            lambda root: _edit_ticket(root, "LDG-0005", subject="Hi" + chr(0x200B) + " there"),
            "LDG-0005",
        ),
        (_break_file(freeze.TICKETS, "no drafted-by line\n"), "tickets.md:1:"),
        (_break_file(freeze.LABELLER, "id,team\n"), "labeller.csv:1:"),
    ],
    ids=[
        "header channel changed",
        "header count changed",
        "label row removed",
        "label row with no ticket",
        "ticket removed",
        "ticket with no scenario",
        "P1 not escalated",
        "routine with two issues",
        "byte-order mark in a body",
        "line separator in a body",
        "zero-width space in a subject",
        "unreadable ticket source",
        "unreadable label file",
    ],
)
def test_check_reports_each_problem(repo: Path, edit: Callable[[Path], None], id_: str) -> None:
    edit(repo)
    problems = check(repo)
    assert problems
    assert any(id_ in p for p in problems), problems


def test_urdu_joiners_are_allowed(repo: Path) -> None:
    _body_with(chr(0x200C))(repo)
    _edit_ticket(repo, "LDG-0003", body="Body of" + chr(0x200D) + " ticket 3.")
    assert check(repo) == []


def _second_pass_disagrees_on(root: Path, id_: str) -> None:
    """Round 1 equals the labeller's labels except on one ticket's urgency."""
    rows = read_labels(root / freeze.LABELLER)
    labels = rows[id_].labels
    rows[id_] = replace(rows[id_], labels=labels.model_copy(update={"urgency": Urgency.P4}))
    write_labels(root / freeze.LABELS / "second-pass-r1.csv", rows.values())


def test_check_includes_the_recheck(repo: Path) -> None:
    _second_pass_disagrees_on(repo, "LDG-0010")
    problems = check(repo)
    assert [p for p in problems if "LDG-0010" in p], problems
    rows = read_labels(repo / freeze.LABELLER)
    entries = flag(rows, read_labels(repo / freeze.LABELS / "second-pass-r1.csv"), 1)
    write_disagreements(repo / freeze.LOG, entries)
    assert any(p.startswith("LDG-0010: round 1: no decision") for p in check(repo))
    decided = [
        e.model_copy(update={"decision": "kept", "reason": "P3: it says so"}) for e in entries
    ]
    write_disagreements(repo / freeze.LOG, decided)
    assert check(repo) == []


def test_check_reports_an_unreadable_log(repo: Path) -> None:
    _second_pass_disagrees_on(repo, "LDG-0010")
    (repo / freeze.LOG).write_text("{not json}\n", encoding="utf-8")
    assert any("disagreements.jsonl:1:" in p for p in check(repo))


def test_main_check_exit_codes(
    repo: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(freeze, "REPO", repo)
    assert main(["check"]) == 0
    assert "no problems" in capsys.readouterr().out
    _edit_ticket(repo, "LDG-0003", channel=Channel.EMAIL)
    assert main(["check"]) == 1
    out = capsys.readouterr().out
    assert "LDG-0003" in out
