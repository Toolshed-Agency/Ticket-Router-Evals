"""The CI notice that the coverage floor can be raised (plan M2-D4)."""

from pathlib import Path

import pytest

from scripts.coverage_notice import main, notice, read_floor
from tests import REPO_ROOT


def test_no_notice_at_the_floor() -> None:
    assert notice(97.71, 97.71) is None


def test_no_notice_just_under_one_point_above() -> None:
    assert notice(98.70, 97.71) is None


def test_notice_at_exactly_one_point_above() -> None:
    text = notice(98.71, 97.71)
    assert text is not None
    assert "98.71" in text
    assert "97.71" in text
    assert "fail_under" in text


def test_notice_compares_whole_hundredths() -> None:
    # In floats, 1.13 - 0.13 is 0.9999999999999999; in hundredths it is exactly 100.
    assert notice(1.13, 0.13) is not None


def test_read_floor(tmp_path: Path) -> None:
    pyproject = tmp_path / "pyproject.toml"
    pyproject.write_text("[tool.coverage.report]\nfail_under = 91.25\n", encoding="utf-8")
    assert read_floor(pyproject) == 91.25


def test_main_prints_a_notice_against_the_repo_floor(capsys: pytest.CaptureFixture[str]) -> None:
    total = read_floor(REPO_ROOT / "pyproject.toml") + 1
    assert main([f"{total:.2f}"]) == 0
    assert capsys.readouterr().out.startswith("::notice::")


def test_main_is_silent_at_the_floor(capsys: pytest.CaptureFixture[str]) -> None:
    floor = read_floor(REPO_ROOT / "pyproject.toml")
    assert main([f"{floor:.2f}"]) == 0
    assert capsys.readouterr().out == ""
