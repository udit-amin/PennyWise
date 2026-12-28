"""NSE's own sector and size for each Nifty 500 company.

This is the one place PennyWise gets a listed company's sector and size, so the
portfolio view, the stock screen and the "what would change" figures can't
disagree. Rupee cut-offs and Screener's labels are only for other stocks.
"""
from __future__ import annotations

import csv
from functools import lru_cache
from importlib import resources


@lru_cache(maxsize=1)
def nse500() -> dict[str, dict]:
    with resources.files("pennywise.data").joinpath("nse500.csv").open() as f:
        return {r["symbol"]: r for r in csv.DictReader(f)}


def apply_listing(holding: dict) -> dict:
    """Overwrite sector and size with NSE's when the company is in the Nifty 500."""
    listing = nse500().get(holding.get("symbol") or "")
    if listing:
        holding["sector"] = listing["sector"]
        holding["market_cap_bucket"] = listing["market_cap_bucket"]
    return holding
