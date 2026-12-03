"""The test-first check: R1 and R2 of plan M2-D2, run on real git histories built in tmp_path."""

import shlex
import subprocess
import sys
from collections.abc import Mapping, Sequence
from pathlib import Path

import pytest

from scripts.check_test_first import (
    Change,
    Commit,
    RunResult,
    check_commit,
    commit_type,
    main,
    read_commits,
    run_tests_at,
)

PYTEST = shlex.join(
    [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "-p", "no:randomly"]
)

RED_TEST = "from a import double\n\n\ndef test_double():\n    assert double(2) == 4\n"
GREEN_TEST = "def test_true():\n    assert True\n"
CODE = "def double(x):\n    return 2 * x\n"


class Repo:
    """A throwaway git repo whose commits are made from {path: text or None (delete)}."""

    def __init__(self, root: Path) -> None:
        self.root = root
        root.mkdir()
        self.git("init", "-q", "-b", "main")
        self.commit("chore: start", {"README.md": "fixture\n"})

    def git(self, *args: str, stdin: str | None = None) -> str:
        result = subprocess.run(
            [
                "git",
                "-c",
                "user.name=Fixture",
                "-c",
                "user.email=fixture@example.invalid",
                "-c",
                "commit.gpgsign=false",
                *args,
            ],
            cwd=self.root,
            input=stdin,
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=True,
        )
        return result.stdout.strip()

    def commit(
        self,
        message: str,
        files: Mapping[str, str | None] | None = None,
        moves: Mapping[str, str] | None = None,
    ) -> str:
        for old, new in (moves or {}).items():
            (self.root / new).parent.mkdir(parents=True, exist_ok=True)
            self.git("mv", old, new)
        for path, text in (files or {}).items():
            if text is None:
                self.git("rm", "-q", path)
            else:
                target = self.root / path
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(text, encoding="utf-8", newline="\n")
                self.git("add", path)
        self.git("commit", "-q", "--no-verify", "-F", "-", stdin=message)
        return self.head()

    def head(self) -> str:
        return self.git("rev-parse", "HEAD")


@pytest.fixture
def repo(tmp_path: Path) -> Repo:
    return Repo(tmp_path / "repo")


def check(
    repo: Repo, base: str, capsys: pytest.CaptureFixture[str], command: str = PYTEST
) -> tuple[int, list[str]]:
    code = main(["--repo", str(repo.root), "--base", base, "--head", "HEAD", "--pytest", command])
    errors = [line for line in capsys.readouterr().out.splitlines() if line.startswith("::error::")]
    return code, errors


@pytest.mark.parametrize(
    ("subject", "expected"),
    [
        ("test(ci): x", "test"),
        ("test!: x", "test"),
        ("test(data)!: x", "test"),
        ("Test: x", "test"),
        ("feat: x", "feat"),
        ("Merge pull request #7 from a/b", None),
    ],
)
def test_commit_type(subject: str, expected: str | None) -> None:
    assert commit_type(subject) == expected


def test_red_test_commit_passes(repo: Repo, capsys: pytest.CaptureFixture[str]) -> None:
    base = repo.head()
    repo.commit("test: pin double", {"tests/test_a.py": RED_TEST})
    repo.commit("feat: add double", {"a.py": CODE})
    assert check(repo, base, capsys) == (0, [])


def test_failing_assertion_counts_as_red(repo: Repo, capsys: pytest.CaptureFixture[str]) -> None:
    repo.commit("feat: add a wrong double", {"a.py": "def double(x):\n    return x\n"})
    base = repo.head()
    repo.commit("test: pin double", {"tests/test_a.py": RED_TEST})
    repo.commit("fix: double doubles", {"a.py": CODE})
    assert check(repo, base, capsys) == (0, [])


def test_green_test_commit_is_reported(repo: Repo, capsys: pytest.CaptureFixture[str]) -> None:
    repo.commit("feat: add double", {"a.py": CODE})
    base = repo.head()
    sha = repo.commit("test: pin double", {"tests/test_a.py": RED_TEST})
    code, errors = check(repo, base, capsys)
    assert code == 1
    assert len(errors) == 1
    assert "R1" in errors[0]
    assert sha[:7] in errors[0]


def test_characterisation_trailer_allows_green(
    repo: Repo, capsys: pytest.CaptureFixture[str]
) -> None:
    repo.commit("feat: add double", {"a.py": CODE})
    base = repo.head()
    repo.commit(
        "test: pin double\n\nTest-First: characterisation, pins x\n",
        {"tests/test_a.py": RED_TEST},
    )
    assert check(repo, base, capsys) == (0, [])


def test_characterisation_needs_a_reason(repo: Repo, capsys: pytest.CaptureFixture[str]) -> None:
    repo.commit("feat: add double", {"a.py": CODE})
    base = repo.head()
    repo.commit("test: pin double\n\nTest-First: characterisation\n", {"tests/test_a.py": RED_TEST})
    code, errors = check(repo, base, capsys)
    assert code == 1
    assert len(errors) == 1
    assert "R1" in errors[0]


def test_test_commit_touching_code_is_reported(
    repo: Repo, capsys: pytest.CaptureFixture[str]
) -> None:
    base = repo.head()
    repo.commit("test: pin double", {"tests/test_a.py": RED_TEST, "evals/x.py": "X = 1\n"})
    code, errors = check(repo, base, capsys)
    assert code == 1
    assert any("R1" in error and "evals/x.py" in error for error in errors)


@pytest.mark.parametrize(
    "files",
    [
        pytest.param({"tests/helpers.py": "Y = 2\n"}, id="helper-only"),
        pytest.param({"tests/test_a.py": None}, id="deletion-only"),
    ],
)
def test_test_commit_without_a_test_module_is_reported(
    repo: Repo, capsys: pytest.CaptureFixture[str], files: Mapping[str, str | None]
) -> None:
    repo.commit(
        "feat: add double\n\nTest-Change: first tests\n",
        {"a.py": CODE, "tests/test_a.py": RED_TEST, "tests/helpers.py": "Y = 1\n"},
    )
    base = repo.head()
    repo.commit("test: tidy", files)
    code, errors = check(repo, base, capsys)
    assert code == 1
    assert len(errors) == 1
    assert "R1" in errors[0]


def test_renamed_test_module_is_run(repo: Repo) -> None:
    repo.commit("feat: add tests\n\nTest-Change: first tests\n", {"tests/test_a.py": RED_TEST})
    base = repo.head()
    repo.commit("test: rename", moves={"tests/test_a.py": "tests/test_b.py"})
    [commit] = read_commits(repo.root, base, "HEAD")
    calls: list[tuple[str, list[str]]] = []

    def run(sha: str, paths: Sequence[str]) -> RunResult:
        calls.append((sha, list(paths)))
        return RunResult(code=1, failed=1)

    assert check_commit(commit, run) == []
    assert calls == [(commit.sha, ["tests/test_b.py"])]


def test_each_test_module_runs_alone(repo: Repo) -> None:
    base = repo.head()
    repo.commit("test: pin two", {"tests/test_a.py": RED_TEST, "tests/test_b.py": RED_TEST})
    [commit] = read_commits(repo.root, base, "HEAD")
    calls: list[list[str]] = []

    def run(sha: str, paths: Sequence[str]) -> RunResult:
        calls.append(list(paths))
        return RunResult(code=1, failed=1)

    assert check_commit(commit, run) == []
    assert sorted(calls) == [["tests/test_a.py"], ["tests/test_b.py"]]


def test_green_module_beside_a_red_one_is_reported(
    repo: Repo, capsys: pytest.CaptureFixture[str]
) -> None:
    # Each module a test commit adds or changes fails on its own (Ajlal, 2026-12-01).
    base = repo.head()
    repo.commit("test: pin two", {"tests/test_a.py": RED_TEST, "tests/test_b.py": GREEN_TEST})
    code, errors = check(repo, base, capsys)
    assert code == 1
    assert len(errors) == 1
    assert "R1" in errors[0]
    assert "tests/test_b.py" in errors[0]
    assert "tests/test_a.py" not in errors[0]


@pytest.mark.parametrize("exit_code", [1, 2])
def test_command_failing_without_running_pytest_is_not_red(
    repo: Repo, capsys: pytest.CaptureFixture[str], exit_code: int
) -> None:
    # uv exits 1 or 2 for its own errors (no lock, a failed download, pytest missing): the
    # tests never ran, so that must not count as red.
    base = repo.head()
    repo.commit("test: pin double", {"tests/test_a.py": RED_TEST})
    command = shlex.join([sys.executable, "-c", f"raise SystemExit({exit_code})"])
    code, errors = check(repo, base, capsys, command)
    assert code == 1
    assert len(errors) == 1
    assert "R1" in errors[0]
    assert "did not run" in errors[0]


@pytest.mark.parametrize(
    "result",
    [
        pytest.param(RunResult(code=1, failed=None), id="exit-1-no-report"),
        pytest.param(RunResult(code=2, failed=None), id="exit-2-no-report"),
        pytest.param(RunResult(code=1, failed=0), id="exit-1-nothing-failed"),
    ],
)
def test_red_needs_a_report_with_a_failure(result: RunResult) -> None:
    commit = Commit(
        sha="0123456789abcdef",
        subject="test: pin x",
        trailers={},
        changes=(Change(status="A", path="tests/test_x.py"),),
    )
    [problem] = check_commit(commit, lambda sha, paths: result)
    assert "did not run" in problem


@pytest.mark.parametrize(
    "moves",
    [
        pytest.param({"tests/test_old.py": "attic/test_old.py"}, id="moved-out"),
        pytest.param({"tests/test_old.py": "tests/old_helpers.py"}, id="renamed-to-a-helper"),
    ],
)
def test_test_commit_removing_a_test_module_is_reported(
    repo: Repo, capsys: pytest.CaptureFixture[str], moves: Mapping[str, str]
) -> None:
    repo.commit("feat: add\n\nTest-Change: first tests\n", {"tests/test_old.py": GREEN_TEST})
    base = repo.head()
    repo.commit("test: replace", {"tests/test_new.py": RED_TEST}, moves=moves)
    code, errors = check(repo, base, capsys)
    assert code == 1
    assert len(errors) == 1
    assert "R1" in errors[0]
    assert "tests/test_old.py" in errors[0]


def test_test_commit_deleting_a_test_module_is_reported(
    repo: Repo, capsys: pytest.CaptureFixture[str]
) -> None:
    # Deleting tests is done in another type with Test-Change (M2-D2(b); Ajlal, 2026-12-01).
    repo.commit("feat: add\n\nTest-Change: first tests\n", {"tests/test_old.py": GREEN_TEST})
    base = repo.head()
    repo.commit("test: replace", {"tests/test_new.py": RED_TEST, "tests/test_old.py": None})
    code, errors = check(repo, base, capsys)
    assert code == 1
    assert len(errors) == 1
    assert "R1" in errors[0]
    assert "tests/test_old.py" in errors[0]


def test_test_commit_moving_code_into_tests_is_reported(
    repo: Repo, capsys: pytest.CaptureFixture[str]
) -> None:
    repo.commit("feat: add x", {"evals/x.py": RED_TEST})
    base = repo.head()
    repo.commit("test: pin x", moves={"evals/x.py": "tests/test_x.py"})
    code, errors = check(repo, base, capsys)
    assert code == 1
    assert len(errors) == 1
    assert "R1" in errors[0]
    assert "evals/x.py" in errors[0]


def test_moving_a_test_out_of_tests_needs_a_reason(
    repo: Repo, capsys: pytest.CaptureFixture[str]
) -> None:
    repo.commit("feat: add\n\nTest-Change: first tests\n", {"tests/test_a.py": RED_TEST})
    base = repo.head()
    repo.commit("refactor: move a test out", moves={"tests/test_a.py": "attic/test_a.py"})
    code, errors = check(repo, base, capsys)
    assert code == 1
    assert len(errors) == 1
    assert "R2" in errors[0]


def test_non_ascii_test_path_is_read_unquoted(
    repo: Repo, capsys: pytest.CaptureFixture[str]
) -> None:
    # git quotes such paths ("tests/test_\303\251.py") unless it is asked not to.
    base = repo.head()
    repo.commit("test: pin double", {"tests/test_é.py": RED_TEST})
    repo.commit("feat: add double", {"a.py": CODE})
    repo.commit("feat: change the test", {"tests/test_é.py": RED_TEST + "\n# changed\n"})
    code, errors = check(repo, base, capsys)
    assert code == 1
    assert len(errors) == 1
    assert "R2" in errors[0]


def test_no_tests_collected_is_reported(repo: Repo, capsys: pytest.CaptureFixture[str]) -> None:
    base = repo.head()
    repo.commit("test: an empty module", {"tests/test_empty.py": "X = 1\n"})
    code, errors = check(repo, base, capsys)
    assert code == 1
    assert len(errors) == 1
    assert "no tests" in errors[0]


def test_runner_failure_is_reported() -> None:
    commit = Commit(
        sha="0123456789abcdef",
        subject="test: pin x",
        trailers={},
        changes=(Change(status="A", path="tests/test_x.py"),),
    )
    [problem] = check_commit(commit, lambda sha, paths: RunResult(code=4, failed=None))
    assert "could not run" in problem
    assert "0123456" in problem


@pytest.mark.parametrize(
    "files",
    [
        pytest.param({"tests/test_a.py": RED_TEST + "\n# changed\n"}, id="change"),
        pytest.param({"tests/test_a.py": None}, id="delete"),
    ],
)
@pytest.mark.parametrize(
    ("message", "problems"),
    [
        pytest.param("feat: x\n", 1, id="no-trailer"),
        pytest.param("feat: x\n\nTest-Change: the reason\n", 0, id="trailer"),
        pytest.param("feat: x\n\nTest-Change:\n", 1, id="trailer-without-reason"),
        pytest.param("feat: x\n\nTest-Change: the reason\n\nMore prose after.\n", 1, id="body"),
    ],
)
def test_other_commit_touching_tests(
    repo: Repo,
    capsys: pytest.CaptureFixture[str],
    files: Mapping[str, str | None],
    message: str,
    problems: int,
) -> None:
    repo.commit("feat: add\n\nTest-Change: first tests\n", {"tests/test_a.py": RED_TEST})
    base = repo.head()
    repo.commit(message, files)
    code, errors = check(repo, base, capsys)
    assert code == (1 if problems else 0)
    assert len(errors) == problems
    assert all("R2" in error for error in errors)


def test_merge_commits_are_skipped(repo: Repo, capsys: pytest.CaptureFixture[str]) -> None:
    base = repo.head()
    repo.git("switch", "-q", "-c", "side")
    repo.commit("feat: add\n\nTest-Change: first tests\n", {"tests/test_a.py": RED_TEST})
    repo.git("switch", "-q", "main")
    repo.commit("docs: note", {"NOTES.md": "note\n"})
    repo.git("merge", "-q", "--no-ff", "--no-verify", "-m", "Merge branch side", "side")
    assert check(repo, base, capsys) == (0, [])


def test_empty_range_passes(repo: Repo, capsys: pytest.CaptureFixture[str]) -> None:
    assert check(repo, repo.head(), capsys) == (0, [])


def test_worktrees_are_removed(repo: Repo, capsys: pytest.CaptureFixture[str]) -> None:
    base = repo.head()
    repo.commit("test: pin double", {"tests/test_a.py": RED_TEST})
    check(repo, base, capsys)
    assert len(repo.git("worktree", "list").splitlines()) == 1


def test_worktree_is_removed_when_the_command_cannot_start(repo: Repo) -> None:
    with pytest.raises(FileNotFoundError):
        run_tests_at(repo.root, repo.head(), [], ["no-such-command-for-the-check"])
    assert len(repo.git("worktree", "list").splitlines()) == 1


def test_the_test_run_writes_utf_8(repo: Repo, monkeypatch: pytest.MonkeyPatch) -> None:
    # On Windows a child Python writing to a pipe or file uses the ANSI code page, so a path like
    # tests/test_é.py reached the caller's output as cp1252 and broke pytest's capture. The
    # variable is cleared first: a caller that already set it would hide the bug.
    monkeypatch.delenv("PYTHONIOENCODING", raising=False)
    probe = "import os, sys; sys.exit(0 if os.environ.get('PYTHONIOENCODING') == 'utf-8' else 3)"
    result = run_tests_at(repo.root, repo.head(), [], [sys.executable, "-c", probe])
    assert result.code == 0
