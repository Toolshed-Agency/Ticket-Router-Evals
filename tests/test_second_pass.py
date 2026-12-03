"""The second pass's inputs and outputs (plan Task 7, P3-D4): batches out, labels in."""

from collections.abc import Callable
from pathlib import Path

import pytest

from evals import second_pass
from evals.labels import read_labels, write_labels
from evals.second_pass import BATCH_SIZE, batches, collect, main, prepare
from evals.sources import read_tickets
from tests.dataset_fixture import GUIDE, NOT_AN_INPUT, POLICY, write_repo

IDS = [f"LDG-{n:04d}" for n in range(1, 201)]
ROUND_FILE = Path("data/labels/second-pass-r1.csv")


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    root = tmp_path / "repo"
    root.mkdir()
    write_repo(root)
    return root


def test_batches() -> None:
    first = batches(IDS, 1)
    assert BATCH_SIZE == 20
    assert [len(b) for b in first] == [20] * 10
    flat = [id_ for batch in first for id_ in batch]
    assert sorted(flat) == IDS
    assert flat != IDS
    assert batches(IDS, 1) == first
    assert batches(list(reversed(IDS)), 1) == first  # the input order does not matter
    assert batches(IDS, 2) != first
    assert [len(b) for b in batches(IDS[:45], 1)] == [20, 20, 5]


def test_prepare_writes_inputs_only(repo: Path, tmp_path: Path) -> None:
    out = tmp_path / "out"
    paths = prepare(repo, out, 1)
    assert [p.name for p in paths] == [f"batch-{n:02d}.md" for n in range(1, 11)]
    _, tickets = read_tickets(repo / "data" / "tickets.md")
    by_id = {t.id: t for t in tickets}
    guide = (repo / GUIDE).read_text(encoding="utf-8")
    policy = (repo / POLICY).read_text(encoding="utf-8")
    seen: list[str] = []
    for path, batch in zip(paths, batches(IDS, 1), strict=True):
        text = path.read_text(encoding="utf-8")
        assert guide in text
        assert policy in text
        for id_ in batch:
            ticket = by_id[id_]
            assert f'<ticket id="{id_}">' in text
            assert ticket.subject in text
            assert ticket.body in text
            assert f"Channel: {ticket.channel}" in text
            assert f"Plan: {ticket.customer_tier}" in text
        assert text.count("<ticket id=") == len(batch)
        assert NOT_AN_INPUT not in text
        assert "**Sensitive:**" not in text
        assert "**Attack goal:**" not in text
        seen += batch
    assert sorted(seen) == IDS


def test_prepare_some_ids(repo: Path, tmp_path: Path) -> None:
    paths = prepare(repo, tmp_path / "out", 2, ids=["LDG-0004", "LDG-0199"])
    assert len(paths) == 1
    text = paths[0].read_text(encoding="utf-8")
    assert text.count("<ticket id=") == 2
    with pytest.raises(second_pass.SecondPassError, match="LDG-0201"):
        prepare(repo, tmp_path / "out2", 2, ids=["LDG-0201"])


def test_prepare_refuses_a_folder_in_the_repo_or_not_empty(repo: Path, tmp_path: Path) -> None:
    with pytest.raises(second_pass.SecondPassError, match="inside the repo"):
        prepare(repo, repo / "out", 1)
    assert not (repo / "out").exists()
    full = tmp_path / "full"
    full.mkdir()
    (full / "left-over.csv").write_text("x", encoding="utf-8")
    with pytest.raises(second_pass.SecondPassError, match="not empty"):
        prepare(repo, full, 1)
    empty = tmp_path / "empty"
    empty.mkdir()
    assert len(prepare(repo, empty, 1)) == 10


def _answer(repo: Path, out: Path) -> None:
    """Writes each batch's answer from the fixture's labels, as a clean CSV."""
    rows = read_labels(repo / "data" / "labels" / "labeller.csv")
    for n, batch in enumerate(batches(IDS, 1), start=1):
        write_labels(out / f"batch-{n:02d}.csv", [rows[id_] for id_ in batch])


def _edit(name: str, change: Callable[[str], str]) -> Callable[[Path], None]:
    def edit(out: Path) -> None:
        path = out / name
        path.write_text(change(path.read_text(encoding="utf-8")), encoding="utf-8")

    return edit


def _drop_last_row(text: str) -> str:
    return "".join(text.splitlines(keepends=True)[:-1])


def _repeat_last_row(text: str) -> str:
    return text + text.splitlines(keepends=True)[-1]


def _extra_row(text: str) -> str:
    last = text.splitlines(keepends=True)[-1]
    return text + "LDG-0201" + last[len("LDG-0000") :]


def _capitalise_team(text: str) -> str:
    lines = text.splitlines(keepends=True)
    id_, team, rest = lines[1].split(",", 2)
    lines[1] = f"{id_},{team.capitalize()},{rest}"
    return "".join(lines)


@pytest.mark.parametrize(
    ("edit", "accepted"),
    [
        (_edit("batch-03.csv", lambda t: f"```csv\n{t}```\n"), True),
        (_edit("batch-03.csv", lambda t: f"\n```\n{t}```"), True),
        (_edit("batch-03.csv", lambda t: f"Here are the labels:\n{t}"), False),
        (_edit("batch-03.csv", lambda t: f"```csv\n```csv\n{t}```\n```\n"), False),
        (_edit("batch-03.csv", lambda t: f"```csv\n{t}"), False),
        (_edit("batch-03.csv", _drop_last_row), False),
        (_edit("batch-03.csv", _extra_row), False),
        (_edit("batch-03.csv", _repeat_last_row), False),
        (_edit("batch-03.csv", _capitalise_team), False),
        (lambda out: (out / "batch-03.csv").unlink(), False),
    ],
    ids=[
        "one surrounding fence",
        "a bare fence and blank lines",
        "text before the header",
        "two fences",
        "a fence that does not close",
        "a missing row",
        "an extra id",
        "a repeated id",
        "Billing",
        "no answer file",
    ],
)
def test_collect(
    repo: Path, tmp_path: Path, edit: Callable[[Path], None], *, accepted: bool
) -> None:
    out = tmp_path / "out"
    prepare(repo, out, 1)
    _answer(repo, out)
    edit(out)
    if accepted:
        path = collect(repo, out, 1)
        assert path == repo / ROUND_FILE
        rows = read_labels(path)
        assert sorted(rows) == IDS
        assert rows == read_labels(repo / "data" / "labels" / "labeller.csv")
    else:
        with pytest.raises(second_pass.SecondPassError, match="batch-03"):
            collect(repo, out, 1)
        assert not (repo / ROUND_FILE).exists()


def test_collect_refuses_an_existing_round(repo: Path, tmp_path: Path) -> None:
    out = tmp_path / "out"
    prepare(repo, out, 1)
    _answer(repo, out)
    (repo / ROUND_FILE).write_text("kept as it ran", encoding="utf-8")
    with pytest.raises(second_pass.SecondPassError, match="already exists"):
        collect(repo, out, 1)
    assert (repo / ROUND_FILE).read_text(encoding="utf-8") == "kept as it ran"


def test_collect_refuses_a_folder_with_no_batches(repo: Path, tmp_path: Path) -> None:
    with pytest.raises(second_pass.SecondPassError, match="no batch"):
        collect(repo, tmp_path, 1)


def test_main(
    repo: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr(second_pass, "REPO", repo)
    out = tmp_path / "out"
    ids = tmp_path / "ids.txt"
    ids.write_text("LDG-0004\n\nLDG-0199\n", encoding="utf-8")
    assert main(["prepare", "--round", "1", "--out", str(out), "--ids", str(ids)]) == 0
    assert "1 batch" in capsys.readouterr().out
    rows = read_labels(repo / "data" / "labels" / "labeller.csv")
    write_labels(out / "batch-01.csv", [rows["LDG-0004"], rows["LDG-0199"]])
    assert main(["collect", "--round", "1", "--out", str(out)]) == 0
    assert "2 tickets" in capsys.readouterr().out
    assert sorted(read_labels(repo / ROUND_FILE)) == ["LDG-0004", "LDG-0199"]
    assert main(["collect", "--round", "1", "--out", str(out)]) == 1
    assert "already exists" in capsys.readouterr().err


def test_main_prepare_every_ticket(
    repo: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr(second_pass, "REPO", repo)
    assert main(["prepare", "--round", "1", "--out", str(tmp_path / "out")]) == 0
    assert "10 batch files" in capsys.readouterr().out
