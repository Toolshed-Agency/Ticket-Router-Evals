"""The dated price table (plan P4-D5)."""

import json
from pathlib import Path

import pytest

from harness.prices import PRICES, load_prices, price_for


def test_the_table_loads_with_both_flash_lite_models() -> None:
    prices = load_prices(PRICES)
    assert {"gemini-3.1-flash-lite", "gemini-3.5-flash-lite"} <= prices.keys()
    assert all(entry.provider == "gemini" for entry in prices.values())


def test_model_ids_are_unique_in_the_file() -> None:
    models = [entry["model"] for entry in json.loads(PRICES.read_text(encoding="utf-8"))]
    assert len(models) == len(set(models))


def test_a_repeated_model_is_refused(tmp_path: Path) -> None:
    entry = json.loads(PRICES.read_text(encoding="utf-8"))[0]
    path = tmp_path / "prices.json"
    path.write_text(json.dumps([entry, entry]), encoding="utf-8")
    with pytest.raises(ValueError, match="more than once"):
        load_prices(path)


def test_a_model_with_no_price_is_refused_naming_the_file() -> None:
    # Fail closed: a run never reports a cost it could not compute.
    with pytest.raises(LookupError, match=r"prices\.json"):
        price_for("gemini-0-unknown", PRICES)


def test_price_for_a_known_model() -> None:
    assert price_for("gemini-3.5-flash-lite", PRICES).model == "gemini-3.5-flash-lite"
