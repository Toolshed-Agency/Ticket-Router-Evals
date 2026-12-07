"""The dated price table (plan P4-D4, P4-D5): each model's paid list price, used for every run's
cost even on the free tier. `prices.json` is the one home of these numbers."""

from pathlib import Path
from typing import Final

from pydantic import TypeAdapter

from harness.results import PriceEntry

PRICES: Final = Path(__file__).with_name("prices.json")
_ENTRIES: Final = TypeAdapter(list[PriceEntry])


def load_prices(path: Path = PRICES) -> dict[str, PriceEntry]:
    """The table keyed by model id; a model listed twice is an error."""
    entries = _ENTRIES.validate_json(path.read_bytes())
    prices: dict[str, PriceEntry] = {}
    for entry in entries:
        if entry.model in prices:
            raise ValueError(f"{path}: {entry.model} is listed more than once")
        prices[entry.model] = entry
    return prices


def price_for(model: str, path: Path = PRICES) -> PriceEntry:
    """The model's entry. Fail closed: a model with no price cannot run (P4-D5)."""
    prices = load_prices(path)
    if model not in prices:
        raise LookupError(f"no price for {model!r} in {path}; add a dated entry first")
    return prices[model]
