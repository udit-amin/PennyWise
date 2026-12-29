"""Combine holdings from several brokers into one portfolio."""
from __future__ import annotations


def merge_holdings(by_broker: dict[str, list[dict]]) -> list[dict]:
    """One row per symbol across brokers, so weights and concentration are real.

    Quantities add up and avg_price becomes the quantity-weighted cost (None if
    any broker didn't report one). ``brokers`` keeps the per-broker quantities.
    """
    merged: dict[str, dict] = {}
    for broker, rows in by_broker.items():
        for row in rows:
            sym, qty = row.get("symbol"), float(row.get("quantity") or 0)
            if not sym:
                continue
            seen = merged.get(sym)
            if seen is None:
                merged[sym] = {**row, "brokers": {broker: qty}}
                continue
            total = seen["quantity"] + qty
            a, b = seen.get("avg_price"), row.get("avg_price")
            known = a is not None and b is not None and total
            seen["avg_price"] = (a * seen["quantity"] + b * qty) / total if known else None
            seen["quantity"] = total
            if row.get("bought_today"):
                seen["bought_today"] = seen.get("bought_today", 0) + row["bought_today"]
            seen["brokers"][broker] = seen["brokers"].get(broker, 0) + qty
            if seen.get("ltp") is None:
                seen["ltp"], seen["ltp_source"] = row.get("ltp"), row.get("ltp_source")
    return list(merged.values())
