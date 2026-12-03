"""Checks the test-first rules on a range of commits (plan M2-D2).

R1: a commit of type `test` touches only `tests/**`, removes no test module, and adds or changes
at least one. Each of those modules is run on its own at that commit and must fail, unless the
commit carries `Test-First: characterisation, <reason>`. Failing means pytest ran and its JUnit
report records a failure or an error: uv exits 1 or 2 for its own errors too, and those are not
red. R2: any other commit that touches `tests/**`, by either path of a rename, carries
`Test-Change: <reason>`. Merge commits are skipped. That the tests pass at the head of the pull
request is checked by the `checks` job, which runs the whole suite there.

    uv run python scripts/check_test_first.py --base main
"""

import argparse
import os
import re
import shlex
import shutil
import subprocess
import tempfile
import xml.etree.ElementTree as ElementTree
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

DEFAULT_PYTEST = "uv run --frozen pytest -q -p no:cacheprovider -p no:randomly"

# Pytest's exit codes: 1 is "tests failed", 2 is "interrupted", which includes collection and
# import errors. Both mean the tests are red, when pytest's report confirms it. 5 is "no tests
# collected".
RED_EXIT_CODES = frozenset({1, 2})
NO_TESTS_COLLECTED = 5

TYPE_PATTERN = re.compile(r"^(?P<type>[A-Za-z]+)(?:\([^()]*\))?!?: ")
CHARACTERISATION = re.compile(r"^characterisation,\s*\S")


@dataclass(frozen=True)
class Change:
    status: str  # git's letter: A, M, D, R, ...
    path: str  # the new path for a rename
    old_path: str | None = None  # the old path for a rename

    @property
    def paths(self) -> tuple[str, ...]:
        return (self.path,) if self.old_path is None else (self.old_path, self.path)

    def __str__(self) -> str:
        return self.path if self.old_path is None else f"{self.old_path} -> {self.path}"


@dataclass(frozen=True)
class RunResult:
    code: int  # the test command's exit code
    failed: int | None  # failures plus errors in pytest's JUnit report; None if none was written

    @property
    def red(self) -> bool:
        return self.code in RED_EXIT_CODES and bool(self.failed)


@dataclass(frozen=True)
class Commit:
    sha: str
    subject: str
    trailers: Mapping[str, tuple[str, ...]]  # keys lower-cased; git reads them case-insensitively
    changes: tuple[Change, ...]


def commit_type(subject: str) -> str | None:
    """The Conventional Commits type, lower-cased, or None if the subject is not conventional."""
    match = TYPE_PATTERN.match(subject)
    return match.group("type").lower() if match else None


def _git(repo: Path, *args: str, stdin: str | None = None) -> str:
    return subprocess.run(
        ["git", *args],
        cwd=repo,
        input=stdin,
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=True,
    ).stdout


def _trailers(repo: Path, message: str) -> dict[str, tuple[str, ...]]:
    found: dict[str, list[str]] = {}
    for line in _git(repo, "interpret-trailers", "--parse", stdin=message).splitlines():
        key, _, value = line.partition(":")
        found.setdefault(key.strip().lower(), []).append(value.strip())
    return {key: tuple(values) for key, values in found.items()}


def _changes(repo: Path, sha: str) -> tuple[Change, ...]:
    # -z: paths come unquoted and NUL-separated. Without it git quotes paths holding non-ASCII
    # characters, quotes or tabs ("tests/test_\303\251.py"), which then read as outside tests/.
    output = _git(
        repo, "diff-tree", "--no-commit-id", "--root", "-r", "-M", "--name-status", "-z", sha
    )
    fields = iter(output.split("\0")[:-1])  # every field ends with NUL, so drop the last ""
    changes = []
    for status in fields:
        if status[0] == "R":
            old_path = next(fields)
            changes.append(Change(status="R", path=next(fields), old_path=old_path))
        else:
            changes.append(Change(status=status[0], path=next(fields)))
    return tuple(changes)


def read_commits(repo: Path, base: str, head: str) -> list[Commit]:
    """The non-merge commits in base..head, oldest first."""
    shas = _git(repo, "rev-list", "--no-merges", "--reverse", f"{base}..{head}").split()
    return [
        Commit(
            sha=sha,
            subject=_git(repo, "log", "-1", "--format=%s", sha).strip(),
            trailers=_trailers(repo, _git(repo, "log", "-1", "--format=%B", sha)),
            changes=_changes(repo, sha),
        )
        for sha in shas
    ]


def _failed(report: Path) -> int | None:
    """Failures plus errors recorded in a JUnit report, or None when there is no report."""
    if not report.is_file():
        return None
    # The report was written by the pytest run this script started, in its own temp directory.
    root = ElementTree.parse(report).getroot()  # noqa: S314
    return sum(
        int(suite.get("failures", "0")) + int(suite.get("errors", "0"))
        for suite in root.iter("testsuite")
    )


def run_tests_at(repo: Path, sha: str, paths: Sequence[str], command: Sequence[str]) -> RunResult:
    """Runs `command + paths` in a temporary detached worktree at `sha`, with a JUnit report."""
    scratch = Path(tempfile.mkdtemp(prefix="test-first-"))
    worktree = scratch / "tree"
    report = scratch / "report.xml"
    try:
        _git(repo, "worktree", "add", "--quiet", "--detach", str(worktree), sha)
        # UTF-8 output on every platform: Windows would use the ANSI code page, and a non-ASCII
        # test path would then reach the caller's output as bytes it cannot decode.
        env = os.environ | {"PYTHONIOENCODING": "utf-8"}
        code = subprocess.run(
            [*command, *paths, f"--junitxml={report}"], cwd=worktree, env=env, check=False
        ).returncode
        return RunResult(code=code, failed=_failed(report))
    finally:
        subprocess.run(
            ["git", "worktree", "remove", "--force", str(worktree)],
            cwd=repo,
            capture_output=True,
            check=False,
        )
        shutil.rmtree(scratch, ignore_errors=True)
        subprocess.run(["git", "worktree", "prune"], cwd=repo, capture_output=True, check=False)


def _in_tests(path: str) -> bool:
    return path.startswith("tests/")


def _is_test_module(path: str) -> bool:
    pure = PurePosixPath(path)
    return pure.parts[0] == "tests" and pure.match("test_*.py")


def _removes_test_module(change: Change) -> bool:
    if change.status == "D":
        return _is_test_module(change.path)
    return (
        change.old_path is not None
        and _is_test_module(change.old_path)
        and not _is_test_module(change.path)
    )


def _module_problem(module: str, result: RunResult) -> str | None:
    if result.red:
        return None
    if result.code == 0:
        return (
            f"R1: {module} passed at its own commit; it must fail first, or the commit "
            "carries 'Test-First: characterisation, <reason>'"
        )
    if result.code == NO_TESTS_COLLECTED:
        return f"R1: no tests were collected from {module}"
    if result.code in RED_EXIT_CODES:
        return (
            f"R1: the tests in {module} did not run: the command exited {result.code} without "
            "a pytest report that records a failure"
        )
    return f"R1: the tests in {module} could not run (exit code {result.code})"


def _check_test_commit(commit: Commit, run: Callable[[str, Sequence[str]], RunResult]) -> list[str]:
    outside = [
        str(change)
        for change in commit.changes
        if not all(_in_tests(path) for path in change.paths)
    ]
    if outside:
        return [f"R1: a test commit touches only tests/**; it also changes {', '.join(outside)}"]
    removed = [str(change) for change in commit.changes if _removes_test_module(change)]
    if removed:
        return [
            f"R1: a test commit removes no test module; it removes {', '.join(removed)}. "
            "Delete or rename tests in another type with a Test-Change trailer"
        ]
    modules = [
        change.path
        for change in commit.changes
        if change.status != "D" and _is_test_module(change.path)
    ]
    if not modules:
        return [
            "R1: a test commit adds or changes a test module (tests/**/test_*.py); to change "
            "only helpers or delete tests, use another type with a Test-Change trailer"
        ]
    first = commit.trailers.get("test-first")
    if first is not None:
        if all(CHARACTERISATION.match(value) for value in first):
            return []
        return ["R1: the Test-First trailer must read 'characterisation, <reason>'"]
    problems = (_module_problem(module, run(commit.sha, [module])) for module in modules)
    return [problem for problem in problems if problem is not None]


def check_commit(commit: Commit, run: Callable[[str, Sequence[str]], RunResult]) -> list[str]:
    """The problems with one commit; `run(sha, paths)` runs test modules at a commit."""
    if commit_type(commit.subject) == "test":
        problems = _check_test_commit(commit, run)
    elif any(_in_tests(path) for change in commit.changes for path in change.paths):
        reasons = commit.trailers.get("test-change", ())
        if reasons and all(reasons):
            problems = []
        else:
            problems = [
                "R2: a commit that is not a test commit and touches tests/** carries "
                "'Test-Change: <reason>' in its trailers"
            ]
    else:
        problems = []
    return [f"{commit.sha[:7]} {commit.subject}: {problem}" for problem in problems]


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0] if __doc__ else None)
    parser.add_argument("--base", required=True, help="the commit the range starts after")
    parser.add_argument("--head", default="HEAD", help="the last commit of the range")
    parser.add_argument("--repo", type=Path, default=Path(), help="the repository")
    parser.add_argument(
        "--pytest",
        default=DEFAULT_PYTEST,
        help="the command that runs tests; it must accept pytest's --junitxml",
    )
    args = parser.parse_args(argv)
    command = shlex.split(args.pytest)
    commits = read_commits(args.repo, args.base, args.head)
    problems = [
        problem
        for commit in commits
        for problem in check_commit(
            commit, lambda sha, paths: run_tests_at(args.repo, sha, paths, command)
        )
    ]
    for problem in problems:
        print(f"::error::{problem}")
    print(f"Checked {len(commits)} commits: {len(problems)} problems.")
    return 1 if problems else 0


if __name__ == "__main__":  # pragma: no cover - run as a script; main() is tested directly
    raise SystemExit(main())
