"""Portfolio data shaped for charting: flat rows, ready for any chart library.

The assistant (Claude, ChatGPT, …) draws the charts. We only hand it numbers it
can plot without doing arithmetic of its own.
"""
from __future__ import annotations

from collections import defaultdict

from pennywise.analytics.classification import asset_class

_FUND_LABELS = {
    "etf": "Index fund / ETF", "gold_silver": "Gold / silver", "mutual_fund": "Mutual fund",
}


def chart_data(holdings: list[dict], risk: dict) -> dict:
    """Rows for allocation, per-holding and profit/loss charts, in rupees and %."""
    priced = [h for h in holdings if h.get("symbol") and h.get("ltp") is not None]
    total = sum(h["quantity"] * h["ltp"] for h in priced)

    rows = []
    by_broker: dict[str, float] = defaultdict(float)
    for h in priced:
        value = h["quantity"] * h["ltp"]
        cost = h["quantity"] * h["avg_price"] if h.get("avg_price") is not None else None
        rows.append({
            "symbol": h["symbol"],
            # Funds have no sector; say what they are instead of "unknown".
            "sector": _FUND_LABELS.get(
                h.get("asset_class")
                or asset_class(h["symbol"], h.get("sector"), h.get("isin")),
                h.get("sector"),
            ),
            "value": round(value, 2),
            "weight_pct": _pct(value, total),
            "invested": round(cost, 2) if cost is not None else None,
            "pnl": round(value - cost, 2) if cost is not None else None,
            "pnl_pct": _pct(value - cost, cost) if cost else None,
        })
        for broker, qty in (h.get("brokers") or {}).items():
            by_broker[broker] += qty * h["ltp"]
    rows.sort(key=lambda r: r["value"], reverse=True)

    with_pnl = sorted((r for r in rows if r["pnl"] is not None), key=lambda r: r["pnl"])
    invested = sum(r["invested"] for r in with_pnl)
    pnl = sum(r["pnl"] for r in with_pnl)

    return {
        "currency": "INR",
        "total_value": round(total, 2),
        "total_invested": round(invested, 2),
        "total_pnl": round(pnl, 2),
        "total_pnl_pct": _pct(pnl, invested),
        "concentration": {
            "largest_pct": rows[0]["weight_pct"] if rows else 0.0,
            "top_5_pct": round(sum(r["weight_pct"] for r in rows[:5]), 2),
            "top_10_pct": round(sum(r["weight_pct"] for r in rows[:10]), 2),
            "holdings_under_3_pct": sum(r["weight_pct"] < 3 for r in rows),
        },
        "biggest_gains": [_gain(r) for r in reversed(with_pnl) if r["pnl"] > 0][:5],
        "biggest_losses": [_gain(r) for r in with_pnl if r["pnl"] < 0][:5],
        "holdings": rows,
        "by_asset_class": _weights(risk.get("asset_allocation")),
        # Sector and market-cap weights cover stocks only, not ETFs or gold.
        "by_sector": _weights(risk.get("sector_weights")),
        "by_market_cap": _weights(risk.get("market_cap_weights")),
        "by_broker": [
            {"label": b, "value": round(v, 2), "weight_pct": _pct(v, total)}
            for b, v in sorted(by_broker.items(), key=lambda kv: -kv[1])
        ],
        "unpriced": risk.get("unpriced", []),
    }


def _gain(row: dict) -> dict:
    return {k: row[k] for k in ("symbol", "pnl", "pnl_pct")}


def _pct(part: float, whole: float) -> float:
    return round(100 * part / whole, 2) if whole else 0.0


def _weights(weights: dict[str, float] | None) -> list[dict]:
    items = sorted((weights or {}).items(), key=lambda kv: -kv[1])
    return [{"label": k, "weight_pct": round(100 * w, 2)} for k, w in items]
