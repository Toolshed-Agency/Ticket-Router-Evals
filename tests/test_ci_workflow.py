"""The workflows run on every pull request, forks included: no secrets, read-only, pinned."""

import re
import shutil
import subprocess
from pathlib import Path
from typing import Any

import pytest
import yaml

from tests import REPO_ROOT

WORKFLOWS = sorted((REPO_ROOT / ".github" / "workflows").glob("*.yml"))
CI = REPO_ROOT / ".github" / "workflows" / "ci.yml"

each_workflow = pytest.mark.parametrize("workflow", WORKFLOWS, ids=lambda path: path.name)


def jobs(workflow: Path) -> dict[str, Any]:
    loaded = yaml.safe_load(workflow.read_text(encoding="utf-8"))
    result: dict[str, Any] = loaded["jobs"]
    return result


def runs(job: dict[str, Any]) -> str:
    """Every `run:` script of a job, joined, so a test can look for a command in any step."""
    return "\n".join(step["run"] for step in job["steps"] if "run" in step)


@each_workflow
def test_workflow_uses_no_secrets(workflow: Path) -> None:
    text = workflow.read_text(encoding="utf-8")
    assert "secrets." not in text
    assert "pull_request_target" not in text


@each_workflow
def test_workflow_is_read_only(workflow: Path) -> None:
    text = workflow.read_text(encoding="utf-8")
    assert re.search(r"^permissions:\n  contents: read$", text, re.MULTILINE)
    assert "write" not in text


@each_workflow
def test_actions_are_pinned_to_commits(workflow: Path) -> None:
    # A moved tag must never change what CI runs (plan P1-D5).
    uses = re.findall(r"uses:\s*(\S+)", workflow.read_text(encoding="utf-8"))
    assert uses
    assert all(re.search(r"@[0-9a-f]{40}$", u) for u in uses), uses


@each_workflow
def test_actionlint_passes(workflow: Path) -> None:
    actionlint = shutil.which("actionlint")
    assert actionlint, "actionlint is missing: run uv sync"
    result = subprocess.run([actionlint, str(workflow)], capture_output=True, text=True)
    assert result.returncode == 0, result.stdout + result.stderr


def test_job_ids_are_fixed() -> None:
    # The ruleset on main will require these names (plan M2-D12).
    assert set(jobs(CI)) == {"checks", "test-first", "audit", "secret-scan"}


def test_checks_measure_coverage() -> None:
    script = runs(jobs(CI)["checks"])
    assert "uv run coverage run -m pytest" in script
    assert "uv run coverage report" in script
    assert re.search(r"diff-cover .*--fail-under=100", script)


def test_test_first_runs_on_pull_requests() -> None:
    job = jobs(CI)["test-first"]
    assert job["if"] == "github.event_name == 'pull_request'"
    checkout = next(s for s in job["steps"] if s.get("uses", "").startswith("actions/checkout@"))
    assert checkout["with"]["fetch-depth"] == 0
    assert "scripts/check_test_first.py" in runs(job)


def test_audit_job() -> None:
    script = runs(jobs(CI)["audit"])
    assert "pip-audit" in script
    assert "zizmor" in script


def test_secret_scan_is_trufflehog_by_checksum() -> None:
    job = jobs(CI)["secret-scan"]
    envs = [step["env"] for step in job["steps"] if "env" in step]
    assert any(
        env.get("VERSION") == "3.99.9" and re.fullmatch(r"[0-9a-f]{64}", env.get("SHA256", ""))
        for env in envs
    ), envs
    script = runs(job)
    assert "sha256sum --check" in script
    assert "--results=verified,unknown" in script
    assert "--fail" in script
    assert "gitleaks" not in CI.read_text(encoding="utf-8")
