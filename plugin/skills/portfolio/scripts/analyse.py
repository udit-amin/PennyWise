"""Analyse a portfolio offline: python3 analyse.py holdings.json

Input:  {"holdings": [{"symbol" or "isin", "quantity", "avg_price", "ltp",
                       "broker", "sector"}, ...]}
        Only symbol/isin and quantity are required. ``sector`` is used only for
        stocks missing from the bundled NSE 500 list.
Output: JSON with totals to check, risk metrics, gaps and chart-ready rows.
"""
import csv
import json
import math
import sys
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from pennywise.analytics.charts import chart_data  # noqa: E402
from pennywise.analytics.classification import asset_class  # noqa: E402
from pennywise.analytics.merge import merge_holdings  # noqa: E402
from pennywise.analytics.risk import analyze_portfolio, gaps  # noqa: E402
from pennywise.analytics.sectors import canonicalize_sector  # noqa: E402

STOCKS = HERE.parent / "data" / "nse500.csv"


def number(row: dict, key: str, where: str) -> float | None:
    value = row.get(key)
    if value is None or value == "":
        return None
    try:
        out = float(str(value).replace(",", "").replace("₹", "").strip())
    except ValueError:
        out = math.nan
    if not math.isfinite(out) or out < 0:
        raise SystemExit(f"{where}: {key} is not a valid number: {value!r}")
    return out


def main(path: str) -> None:
    with STOCKS.open() as f:
        stocks = list(csv.DictReader(f))
    by_symbol = {s["symbol"]: s for s in stocks}
    by_isin = {s["isin"]: s for s in stocks}

    data = json.loads(Path(path).read_text())
    rows = data["holdings"] if isinstance(data, dict) else data
    if not rows:
        raise SystemExit("No holdings given.")

    by_broker: dict[str, list[dict]] = defaultdict(list)
    for i, raw in enumerate(rows, 1):
        isin = str(raw.get("isin") or "").strip().upper()
        symbol = str(raw.get("symbol") or "").strip().upper().removesuffix("-EQ")
        # ISINs are exact; a symbol may have been read off a screenshot.
        known = by_isin.get(isin) or by_symbol.get(symbol)
        symbol = known["symbol"] if known else symbol or isin
        where = f"Holding {i} ({symbol or 'no symbol'})"
        quantity = number(raw, "quantity", where)
        if not symbol or not quantity:
            raise SystemExit(f"{where}: needs a symbol or ISIN, and a quantity above 0.")
        sector = known["sector"] if known else canonicalize_sector(raw.get("sector"))
        if sector == "unknown":
            sector = canonicalize_sector(symbol)  # catches ETFs and gold
        by_broker[str(raw.get("broker") or "unspecified").lower()].append({
            "symbol": symbol,
            "quantity": quantity,
            "avg_price": number(raw, "avg_price", where),
            # A price of 0 means "no price", not a worthless holding.
            "ltp": number(raw, "ltp", where) or None,
            "sector": sector,
            "isin": isin or (known["isin"] if known else None),
            "market_cap_bucket": known["market_cap_bucket"] if known else None,
        })

    holdings = merge_holdings(by_broker)
    risk = analyze_portfolio(holdings)
    print(json.dumps({
        "check": {
            "rows_read": len(rows),
            "distinct_stocks": len(holdings),
            "total_invested": round(
                sum(h["quantity"] * (h["avg_price"] or 0) for h in holdings), 2
            ),
            "total_value": round(risk["total_value"], 2),
            "without_avg_price": [h["symbol"] for h in holdings if h["avg_price"] is None],
            "without_price": risk["unpriced"],
            "without_sector": [
                h["symbol"] for h in holdings
                if h["sector"] == "unknown"
                and asset_class(h["symbol"], None, h.get("isin")) == "stock"
            ],
        },
        "risk": risk,
        "gaps": gaps(risk),
        "charts": chart_data(holdings, risk),
    }, indent=1))


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    main(sys.argv[1])
