"""The dev tools' settings and local guards (plan M2-D3 to M2-D8, M2-D13)."""

import json
import re
import subprocess
import sys
import tomllib
from pathlib import Path
from typing import Any

import pytest
import yaml

from tests import REPO_ROOT


def pyproject() -> dict[str, Any]:
    with (REPO_ROOT / "pyproject.toml").open("rb") as file:
        return tomllib.load(file)


def test_dev_tools_are_pinned_exactly() -> None:
    dev = pyproject()["dependency-groups"]["dev"]
    assert dev
    for entry in dev:
        if entry == "ticket-router-evals[tracing]":  # the project's own extra, pinned below
            continue
        assert re.fullmatch(r"[A-Za-z0-9_.-]+==\S+", entry), entry


def test_the_tracing_extra_is_pinned_exactly_to_one_version() -> None:
    tracing = pyproject()["project"]["optional-dependencies"]["tracing"]
    assert sorted(re.sub(r"==.*", "", e) for e in tracing) == [
        "opentelemetry-exporter-otlp-proto-http",
        "opentelemetry-sdk",
    ]
    versions = set()
    for entry in tracing:
        match = re.fullmatch(r"[A-Za-z0-9_.-]+==(\S+)", entry)
        assert match, entry
        versions.add(match.group(1))
    assert len(versions) == 1  # P4-D2: the two packages at the same version


def test_coverage_is_branch_with_a_floor() -> None:
    coverage = pyproject()["tool"]["coverage"]
    assert coverage["run"]["branch"] is True
    assert coverage["run"]["source"] == ["harness", "router", "evals", "scripts"]
    assert coverage["report"]["precision"] == 2
    # The floor is raised by hand when coverage rises and never lowered (M2-D4).
    assert coverage["report"]["fail_under"] >= 97.71


# coverage.py's default exclusion pattern, with whatever follows it on the line.
NO_COVER = re.compile(r"#\s*pragma[:\s]?\s*no\s*cover(?P<rest>.*)", re.IGNORECASE)


def test_coverage_exclusions_give_a_reason() -> None:
    # A line leaves coverage only with the pragma and a reason in the same comment (M2-D4).
    bare = [
        f"{path.relative_to(REPO_ROOT).as_posix()}:{number}"
        for source in pyproject()["tool"]["coverage"]["run"]["source"]
        for path in sorted((REPO_ROOT / source).rglob("*.py"))
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1)
        if (match := NO_COVER.search(line)) and not re.search(r"\w", match.group("rest"))
    ]
    assert bare == []


def test_pyright_defers_to_mypy() -> None:
    assert pyproject()["tool"]["pyright"]["typeCheckingMode"] == "basic"


def test_mutmut_modules_exist() -> None:
    only_mutate = pyproject()["tool"]["mutmut"]["only_mutate"]
    assert only_mutate
    for path in only_mutate:
        assert (REPO_ROOT / path).is_file(), path


def test_the_dataset_modules_are_mutated() -> None:
    # Plan P3-D11: they build the records, derive gold and write the split and lock.
    mutmut = pyproject()["tool"]["mutmut"]
    modules = {"evals/sources.py", "evals/labels.py", "evals/freeze.py"}
    assert modules <= set(mutmut["only_mutate"])
    tests = {"tests/test_sources.py", "tests/test_labels.py", "tests/test_freeze.py"}
    assert tests <= set(mutmut["pytest_add_cli_args_test_selection"])


def test_protected_paths_are_denied() -> None:
    settings = json.loads((REPO_ROOT / ".claude" / "settings.json").read_text(encoding="utf-8"))
    rules = {"Edit(/results/**)", "Edit(/data/test.lock)", "Edit(/docs/schemas/**)", "Read(/.env)"}
    # Plan P3-D9: nobody opens the test set, or what reveals it, while tuning.
    rules |= {
        "Read(/data/tickets_test.jsonl)",
        "Edit(/data/tickets_test.jsonl)",
        "Read(/data/scenarios.csv)",
        "Read(/data/labels/**)",
        "Read(/data/disagreements.jsonl)",
    }
    assert rules <= set(settings["permissions"]["deny"])


@pytest.mark.parametrize("path", [".claude/settings.local.json", "mutants/"])
def test_ignored_without_a_global_ignore_file(path: str, tmp_path: Path) -> None:
    # The maintainer's global ignore file hides these today; the repo must hide them on its own.
    empty = tmp_path / "ignore"
    empty.write_text("", encoding="utf-8")
    result = subprocess.run(
        ["git", "-c", f"core.excludesFile={empty.as_posix()}", "check-ignore", "-q", path],
        cwd=REPO_ROOT,
        check=False,
    )
    assert result.returncode == 0


def stop_check_config() -> dict[str, Any]:
    text = (REPO_ROOT / ".claude" / "dev-playbook.json").read_text(encoding="utf-8")
    config: dict[str, Any] = json.loads(text)
    return config


def test_stop_check_config_keys() -> None:
    config = stop_check_config()
    allowed = {
        "static",
        "test",
        "exclude",
        "testGlobs",
        "watch",
        "timeoutSeconds",
        "format",
        "formatGlobs",
    }
    assert set(config) <= allowed
    assert "{exclude}" in config["test"]


def test_stop_check_runs_what_ci_runs() -> None:
    workflow = yaml.safe_load((REPO_ROOT / ".github" / "workflows" / "ci.yml").read_text("utf-8"))
    runs = {step["run"] for step in workflow["jobs"]["checks"]["steps"] if "run" in step}
    for command in stop_check_config()["static"].split("&&"):
        assert command.strip() in runs, command


def pre_commit_config() -> dict[str, Any]:
    text = (REPO_ROOT / ".pre-commit-config.yaml").read_text(encoding="utf-8")
    config: dict[str, Any] = yaml.safe_load(text)
    return config


def test_no_tests_at_commit_time() -> None:
    # A hook that ran the tests at commit time would refuse every R1 test commit (M2-D8).
    config = pre_commit_config()
    assert config["default_install_hook_types"] == ["pre-commit", "pre-push"]
    hooks = [hook for repo in config["repos"] for hook in repo["hooks"]]
    slow = [hook for hook in hooks if "pytest" in hook["entry"] or "mypy" in hook["entry"]]
    assert slow
    for hook in slow:
        assert hook["stages"] == ["pre-push"], hook["id"]


def test_pre_commit_config_is_valid() -> None:
    result = subprocess.run(
        [sys.executable, "-m", "pre_commit", "validate-config", ".pre-commit-config.yaml"],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
