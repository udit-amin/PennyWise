"""Asset-class classification for portfolio holdings.

Groww's portfolio page splits the universe by asset class first (Stocks vs
Gold/Silver vs ETFs) and only computes market-cap weights *within stocks*.
We do the same so non-equity instruments don't pollute the mcap pie.
"""
from __future__ import annotations


import re

# Index funds named after what they track, e.g. MOSMALL250, MIDCAPETF, NEXT50.
_INDEX_FUND = re.compile(r"(SMALL|MID|LARGE|NEXT|TOP|JUNIOR)(CAP)?\d{2,3}|(SMALL|MID)CAP")


def asset_class(symbol: str | None, sector: str | None = None, isin: str | None = None) -> str:
    """Return one of: 'gold_silver', 'etf', 'stock', 'unknown'.

    Order of precedence: symbol pattern → ISIN → canonicalized sector → default
    stock. Indian fund units have ISINs starting INF, company shares INE.
    Symbol patterns are checked first because Screener has no pages for these
    instruments, so the canonical sector for them is already 'ETF / Index'.
    """
    if symbol:
        sym = symbol.upper()
        if any(tok in sym for tok in ("GOLD", "SLVR", "SILVER")):
            return "gold_silver"
        if any(tok in sym for tok in ("NIFTY", "ETF", "BEES", "SENSEX", "LIQUID")):
            return "etf"
        if (isin or "").upper().startswith("INF") or (not isin and _INDEX_FUND.search(sym)):
            return "etf"
    if sector == "ETF / Index":
        return "etf"
    if not symbol:
        return "unknown"
    return "stock"
