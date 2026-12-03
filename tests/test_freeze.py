"""The check before the freeze (plan Task 5) and the freeze itself (plan Task 9)."""

import hashlib
import re
from collections import Counter
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from typing import Final

import pytest

from evals import freeze
from evals.dataset import GoldLabels, TicketRecord, load_tickets, read_dataset_version
from evals.freeze import build_records, check, check_lock, lock_line, main, score, split
from evals.labels import LabelRow, flag, read_labels, write_disagreements, write_labels
from evals.mix import SLICE_SPLIT
from evals.scenarios import read_csv
from evals.sources import read_tickets, render_tickets
from evals.validate import validate_dataset
from router.schema import Channel, Language, Team, Urgency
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


# The freeze (plan Task 9): the split, the lock and the frozen dataset.


def _records(root: Path) -> list[TicketRecord]:
    drafted_by, tickets = read_tickets(root / freeze.TICKETS)
    scenarios = read_csv(root / freeze.SCENARIOS)
    records, problems = build_records(
        drafted_by, tickets, scenarios, read_labels(root / freeze.LABELLER)
    )
    assert problems == []
    return records


def _with(record: TicketRecord, language: Language, team: Team) -> TicketRecord:
    gold = record.gold.model_copy(update={"language": language, "team": team})
    return record.model_copy(update={"gold": gold})


def test_score_by_hand(repo: Path) -> None:
    base = _records(repo)[:8]
    everything = [
        _with(r, Language.EN if i < 4 else Language.UR, Team.BILLING) for i, r in enumerate(base)
    ]
    # en: 4 x 2 - 4 = 4; ur: 4 x 0 - 4 = -4; billing: 4 x 2 - 8 = 0. 16 + 16 + 0 = 32.
    assert score(everything[:2], everything) == 32


def test_split_matches_the_mix(repo: Path) -> None:
    dev, test = split(_records(repo))
    assert len(dev) + len(test) == 200
    assert not {r.id for r in dev} & {r.id for r in test}
    for slice_, (n_dev, n_test) in SLICE_SPLIT.items():
        assert sum(r.meta is not None and r.meta.slice is slice_ for r in dev) == n_dev
        assert sum(r.meta is not None and r.meta.slice is slice_ for r in test) == n_test
    assert [r.id for r in dev] == sorted(r.id for r in dev)
    assert [r.id for r in test] == sorted(r.id for r in test)


def test_split_is_deterministic(repo: Path) -> None:
    records = _records(repo)
    assert split(records) == split(list(reversed(records)))


def test_split_spreads_language_and_team(repo: Path) -> None:
    records = _records(repo)
    _, test = split(records)
    for field in ("language", "team"):
        total = Counter(getattr(r.gold, field) for r in records)
        in_test = Counter(getattr(r.gold, field) for r in test)
        for value, n in total.items():
            assert abs(in_test[value] - n / 4) <= 2, (value, in_test[value], n)


def test_lock_line_ignores_line_endings() -> None:
    lf = b'{"id": "LDG-0001"}\n{"id": "LDG-0002"}\n'
    line = lock_line(lf)
    assert line == lock_line(lf.replace(b"\n", b"\r\n"))
    assert re.fullmatch(r"[0-9a-f]{64}  tickets_test\.jsonl\n", line)
    assert line == f"{hashlib.sha256(lf).hexdigest()}  tickets_test.jsonl\n"


def _write_test_and_lock(root: Path) -> None:
    (root / freeze.TEST).write_bytes(b'{"id": "LDG-0001"}\n')
    (root / freeze.LOCK).write_text(lock_line(b'{"id": "LDG-0001"}\n'), encoding="utf-8")


@pytest.mark.parametrize(
    ("edit", "ok"),
    [
        (lambda root: None, True),
        (lambda root: (root / freeze.TEST).write_bytes(b'{"id": "LDG-0002"}\n'), False),
        (lambda root: (root / freeze.LOCK).unlink(), False),
        (lambda root: (root / freeze.TEST).unlink(), False),
    ],
    ids=["matching", "one byte changed", "no lock", "no test file"],
)
def test_check_lock(tmp_path: Path, edit: Callable[[Path], None], ok: bool) -> None:
    (tmp_path / "data").mkdir()
    _write_test_and_lock(tmp_path)
    edit(tmp_path)
    assert (check_lock(tmp_path) == []) is ok


URDU: Final = "".join(map(chr, (0x0645, 0x06CC, 0x0631, 0x0627, 0x0020, 0x0628, 0x0644)))


def _outputs(root: Path) -> dict[Path, bytes]:
    paths = (freeze.DEV, freeze.TEST, freeze.VERSION, freeze.LOCK)
    return {p: (root / p).read_bytes() for p in paths if (root / p).exists()}


def test_freeze_writes_the_dataset_once(repo: Path) -> None:
    _edit_ticket(repo, "LDG-0002", body=f"{URDU} ticket 2.")
    assert freeze.freeze(repo) == []
    files = _outputs(repo)
    assert len(files) == 4
    assert files[freeze.DEV].count(b"\n") == 150
    assert files[freeze.TEST].count(b"\n") == 50
    for content in files.values():
        assert b"\r" not in content
    dev = load_tickets(repo / freeze.DEV)
    test = load_tickets(repo / freeze.TEST)
    assert validate_dataset(dev, test) == []
    assert read_dataset_version(repo / freeze.VERSION) == "1.0"
    assert files[freeze.VERSION] == b"1.0\n"
    assert check_lock(repo) == []
    both = (files[freeze.DEV] + files[freeze.TEST]).decode("utf-8")
    assert URDU in both
    assert "\\u06" not in both
    assert freeze.freeze(repo)
    assert _outputs(repo) == files


def test_freeze_refuses_when_check_fails(repo: Path) -> None:
    _edit_ticket(repo, "LDG-0003", channel=Channel.EMAIL)
    problems = freeze.freeze(repo)
    assert any("LDG-0003" in p for p in problems)
    assert _outputs(repo) == {}


def test_main_freeze_exit_codes(
    repo: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(freeze, "REPO", repo)
    assert main(["freeze"]) == 0
    assert "tickets_test.jsonl" in capsys.readouterr().out
    assert main(["freeze"]) == 1
    assert "already exists" in capsys.readouterr().out
