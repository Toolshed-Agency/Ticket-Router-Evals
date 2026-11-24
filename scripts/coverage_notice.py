"""Prints a CI notice when branch coverage is 1.00 point or more above its floor (plan M2-D4).

The floor's only home is `fail_under` in `pyproject.toml`. It is raised by hand, never lowered;
this notice says when raising it is due.

    uv run python scripts/coverage_notice.py "$(uv run coverage report --format=total)"
"""

import argparse
import tomllib
from collections.abc import Sequence
from pathlib import Path

PYPROJECT = Path(__file__).resolve().parents[1] / "pyproject.toml"
MARGIN_HUNDREDTHS = 100


def notice(total: float, floor: float) -> str | None:
    """The notice text when `total` is 1.00 point or more above `floor`, else None.

    Compared in whole hundredths: in floats, some pairs one point apart differ by just under 1
    (1.13 - 0.13 is 0.9999999999999999).
    """
    if round(total * 100) - round(floor * 100) < MARGIN_HUNDREDTHS:
        return None
    return (
        f"Branch coverage is {total:.2f}%, 1.00 point or more above the floor of {floor:.2f}%. "
        "Raise fail_under in pyproject.toml in a commit."
    )


def read_floor(pyproject: Path) -> float:
    with pyproject.open("rb") as file:
        return float(tomllib.load(file)["tool"]["coverage"]["report"]["fail_under"])


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0] if __doc__ else None)
    parser.add_argument("total", type=float, help="the total from coverage report --format=total")
    args = parser.parse_args(argv)
    text = notice(args.total, read_floor(PYPROJECT))
    if text is not None:
        print(f"::notice::{text}")
    return 0


if __name__ == "__main__":  # pragma: no cover - run as a script; main() is tested directly
    raise SystemExit(main())
