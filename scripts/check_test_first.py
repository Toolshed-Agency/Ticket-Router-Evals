"""Checks the test-first rules on a range of commits (plan M2-D2).

R1: a commit of type `test` touches only `tests/**`, adds or changes at least one test module,
and those modules fail when run at that commit, unless the commit carries
`Test-First: characterisation, <reason>`. R2: any other commit that touches `tests/**` carries
`Test-Change: <reason>`. Merge commits are skipped. That the tests pass at the head of the pull
request is checked by the `checks` job, which runs the whole suite there.

    uv run python scripts/check_test_first.py --base main
"""

import argparse
import re
import shlex
import shutil
import subprocess
import tempfile
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

DEFAULT_PYTEST = "uv run --frozen pytest -q -p no:cacheprovider -p no:randomly"

# Pytest's exit codes: 1 is "tests failed", 2 is "interrupted", which includes collection and
# import errors. Both mean the tests are red. 5 is "no tests collected".
RED_EXIT_CODES = frozenset({1, 2})
NO_TESTS_COLLECTED = 5

TYPE_PATTERN = re.compile(r"^(?P<type>[A-Za-z]+)(?:\([^()]*\))?!?: ")
CHARACTERISATION = re.compile(r"^characterisation,\s*\S")


@dataclass(frozen=True)
class Change:
    status: str  # git's letter: A, M, D, R, ...
    path: str  # the new path for a rename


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
    output = _git(repo, "diff-tree", "--no-commit-id", "--root", "-r", "-M", "--name-status", sha)
    changes = []
    for line in output.splitlines():
        status, *paths = line.split("\t")
        changes.append(Change(status=status[0], path=paths[-1]))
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


def run_tests_at(repo: Path, sha: str, paths: Sequence[str], command: Sequence[str]) -> int:
    """The exit code of `command + paths` in a temporary detached worktree at `sha`."""
    worktree = Path(tempfile.mkdtemp(prefix="test-first-"))
    try:
        _git(repo, "worktree", "add", "--quiet", "--detach", str(worktree), sha)
        return subprocess.run([*command, *paths], cwd=worktree, check=False).returncode
    finally:
        subprocess.run(
            ["git", "worktree", "remove", "--force", str(worktree)],
            cwd=repo,
            capture_output=True,
            check=False,
        )
        shutil.rmtree(worktree, ignore_errors=True)
        subprocess.run(["git", "worktree", "prune"], cwd=repo, capture_output=True, check=False)


def _is_test_module(path: str) -> bool:
    pure = PurePosixPath(path)
    return pure.parts[0] == "tests" and pure.match("test_*.py")


def _check_test_commit(commit: Commit, run: Callable[[str, Sequence[str]], int]) -> list[str]:
    outside = [change.path for change in commit.changes if not change.path.startswith("tests/")]
    if outside:
        return [f"R1: a test commit touches only tests/**; it also changes {', '.join(outside)}"]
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
    code = run(commit.sha, modules)
    if code in RED_EXIT_CODES:
        return []
    if code == 0:
        return [
            "R1: the tests passed at their own commit; they must fail first, or the commit "
            "carries 'Test-First: characterisation, <reason>'"
        ]
    if code == NO_TESTS_COLLECTED:
        return [f"R1: no tests were collected from {', '.join(modules)}"]
    return [f"R1: the tests could not run (pytest exit code {code})"]


def check_commit(commit: Commit, run: Callable[[str, Sequence[str]], int]) -> list[str]:
    """The problems with one commit; `run(sha, paths)` runs test modules at a commit."""
    if commit_type(commit.subject) == "test":
        problems = _check_test_commit(commit, run)
    elif any(change.path.startswith("tests/") for change in commit.changes):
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
    parser.add_argument("--pytest", default=DEFAULT_PYTEST, help="the command that runs tests")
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
