"""The dev tools' settings (plan M2-D3 to M2-D5, M2-D13): pinned, measured, and only ever raised."""

import re
import tomllib
from typing import Any

from tests import REPO_ROOT


def pyproject() -> dict[str, Any]:
    with (REPO_ROOT / "pyproject.toml").open("rb") as file:
        return tomllib.load(file)


def test_dev_tools_are_pinned_exactly() -> None:
    dev = pyproject()["dependency-groups"]["dev"]
    assert dev
    for entry in dev:
        assert re.fullmatch(r"[A-Za-z0-9_.-]+==\S+", entry), entry


def test_coverage_is_branch_with_a_floor() -> None:
    coverage = pyproject()["tool"]["coverage"]
    assert coverage["run"]["branch"] is True
    assert coverage["run"]["source"] == ["harness", "router", "evals", "scripts"]
    assert coverage["report"]["precision"] == 2
    # The floor is raised by hand when coverage rises and never lowered (M2-D4).
    assert coverage["report"]["fail_under"] >= 97.71


def test_pyright_defers_to_mypy() -> None:
    assert pyproject()["tool"]["pyright"]["typeCheckingMode"] == "basic"


def test_mutmut_modules_exist() -> None:
    only_mutate = pyproject()["tool"]["mutmut"]["only_mutate"]
    assert only_mutate
    for path in only_mutate:
        assert (REPO_ROOT / path).is_file(), path
