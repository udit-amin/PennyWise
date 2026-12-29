"""Capital gains on Indian listed shares, from a list of trades.

Rules used (tax year 2026-27, Income-tax Act 2025; unchanged by Budget 2026):
  * long-term means held for more than 12 months;
  * shares and equity funds: 20% short-term; 12.5% long-term, on the part above
    Rs 1.25 lakh a year;
  * gold and silver funds: 12.5% long-term with no allowance; short-term gains are
    taxed at the owner's income-tax slab, which we don't know;
  * 4% cess on top. Surcharge, brokerage and other charges are not included;
  * the oldest shares are treated as sold first;
  * short-term losses reduce any gain, long-term losses only long-term gains.
"""
from __future__ import annotations

from collections import defaultdict, deque
from datetime import date

from pennywise.analytics.classification import asset_class

SHORT_RATE, LONG_RATE, CESS = 0.20, 0.125, 1.04
ALLOWANCE = 125_000.0
_TINY = 1e-6


def long_term_from(bought: date) -> date:
    """First day a sale counts as long-term: the day after a full year."""
    try:
        anniversary = bought.replace(year=bought.year + 1)
    except ValueError:  # 29 February
        anniversary = date(bought.year + 1, 3, 1)
        return anniversary
    return date.fromordinal(anniversary.toordinal() + 1)


def tax_year_start(today: date) -> date:
    return date(today.year if today.month >= 4 else today.year - 1, 4, 1)


def match_trades(trades: list[dict]) -> tuple[dict[str, deque], list[dict], dict[str, float]]:
    """First in, first out, per ISIN.

    Each trade: isin, symbol, date, side ("BUY"/"SELL"), quantity, value.
    Returns open lots, completed sales, and quantities sold without a known purchase.
    Shares bought and sold on the same day are intraday trades: business income,
    not capital gains, so they are netted off first.
    """
    by_day: dict[tuple, dict] = {}
    for t in trades:
        day = by_day.setdefault((t["date"], t["isin"]), {
            "symbol": t["symbol"], "BUY": [0.0, 0.0], "SELL": [0.0, 0.0],
        })
        day[t["side"]][0] += t["quantity"]
        day[t["side"]][1] += t["value"]

    lots: dict[str, deque] = defaultdict(deque)
    sales: list[dict] = []
    unmatched: dict[str, float] = defaultdict(float)
    for (day, isin), d in sorted(by_day.items(), key=lambda kv: kv[0]):
        (bought, buy_value), (sold, sell_value) = d["BUY"], d["SELL"]
        intraday = min(bought, sold)
        if bought - intraday > _TINY:
            lots[isin].append(
                {"date": day, "quantity": bought - intraday, "price": buy_value / bought}
            )
        remaining = sold - intraday
        while remaining > _TINY and lots[isin]:
            lot = lots[isin][0]
            quantity = min(remaining, lot["quantity"])
            sales.append({
                "isin": isin, "symbol": d["symbol"], "sold": day,
                "gain": quantity * (sell_value / sold - lot["price"]),
                "long_term": day >= long_term_from(lot["date"]),
            })
            lot["quantity"] -= quantity
            remaining -= quantity
            if lot["quantity"] <= _TINY:
                lots[isin].popleft()
        if remaining > _TINY:
            unmatched[isin] += remaining
    return lots, sales, dict(unmatched)


def equity_tax(short: float, long: float) -> float:
    """Tax on a year's net equity gains, after setting off losses."""
    if short < 0:
        short, long = 0.0, long + short if long > 0 else long
    return CESS * (SHORT_RATE * short + LONG_RATE * max(0.0, long - ALLOWANCE))


def _is_metal(holding: dict) -> bool:
    kind = asset_class(holding.get("symbol"), holding.get("sector"), holding.get("isin"))
    return kind == "gold_silver"


def _split(lots: list[dict], price: float, quantity: float, on: date) -> tuple[float, float]:
    """(short-term, long-term) gain from selling ``quantity``, oldest first."""
    short = long = 0.0
    for lot in lots:
        take = min(quantity, lot["quantity"])
        if take <= _TINY:
            break
        gain = take * (price - lot["price"])
        if on >= long_term_from(lot["date"]):
            long += gain
        else:
            short += gain
        quantity -= take
    return short, long


def tax_report(
    trades: list[dict],
    holdings: list[dict],
    today: date,
    selling: dict[str, float] | None = None,
) -> dict:
    """What selling each holding would mean for tax, today and after waiting."""
    lots, sales, unmatched = match_trades(trades)
    start = tax_year_start(today)
    by_isin = {h["isin"]: h for h in holdings if h.get("isin")}
    metals = {i for i, h in by_isin.items() if _is_metal(h)}
    this_year = [
        s for s in sales
        if s["sold"] >= start and s["isin"] not in metals and not _is_metal(s)
    ]
    short_done = sum(s["gain"] for s in this_year if not s["long_term"])
    long_done = sum(s["gain"] for s in this_year if s["long_term"])
    tax_so_far = equity_tax(short_done, long_done)

    isin_of = {}
    for t in trades:
        isin_of[t["symbol"]] = t["isin"]

    rows, unclear = [], []
    sale_short = sale_long = 0.0
    sale_problems = []
    for h in holdings:
        symbol, price, held = h["symbol"], h.get("ltp"), float(h.get("quantity") or 0)
        isin = h.get("isin") or isin_of.get(symbol)
        own = list(lots.get(isin, ()))
        known = sum(lot["quantity"] for lot in own)
        want = (selling or {}).get(symbol)
        if not price or not own or abs(known - held) > max(0.01, held * 0.001) or isin in unmatched:
            unclear.append({
                "symbol": symbol, "you_hold": held, "trades_explain": round(known, 4),
                "why": "no price" if not price else
                "the trades don't add up to what you hold: a split, bonus, demerger, transfer "
                "or a trade outside the report",
            })
            if want:
                sale_problems.append(symbol)
            continue
        metal = isin in metals or _is_metal(h)
        short, long = _split(own, price, held, today)
        row = {
            "symbol": symbol,
            "quantity": held,
            "short_term_quantity": round(
                sum(lot["quantity"] for lot in own if today < long_term_from(lot["date"])), 4
            ),
            "short_term_gain": round(short),
            "long_term_gain": round(long),
            "oldest_purchase": own[0]["date"].isoformat(),
            "gold_or_silver_fund": metal,
        }
        if metal:
            row["tax_if_all_sold_now"] = round(CESS * LONG_RATE * max(0.0, long))
            if short > 0:
                row["note"] = "the short-term part is taxed at your income-tax slab, not included"
        else:
            now = equity_tax(short_done + short, long_done + long) - tax_so_far
            row["tax_if_all_sold_now"] = round(now)
            waiting = [
                lot for lot in own if today < long_term_from(lot["date"]) and price > lot["price"]
            ]
            if waiting:
                moved = sum(lot["quantity"] * (price - lot["price"]) for lot in waiting)
                later = equity_tax(short_done + short - moved, long_done + long + moved) - tax_so_far
                row["all_gains_long_term_from"] = long_term_from(waiting[-1]["date"]).isoformat()
                row["next_lot_long_term_from"] = long_term_from(waiting[0]["date"]).isoformat()
                row["tax_saved_by_waiting"] = round(now - later)
        rows.append(row)
        if want:
            if want > held + _TINY:
                sale_problems.append(symbol)
                continue
            s, g = _split(own, price, want, today)
            if metal:
                sale_problems.append(symbol)
            else:
                sale_short, sale_long = sale_short + s, sale_long + g

    equity = [r for r in rows if not r["gold_or_silver_fund"]]
    allowance_left = max(0.0, ALLOWANCE - max(0.0, long_done + min(0.0, short_done)))
    out = {
        "tax_year": f"{start.year}-{(start.year + 1) % 100:02d}",
        "ends": date(start.year + 1, 3, 31).isoformat(),
        "sold_this_year": {
            "short_term_gain": round(short_done),
            "long_term_gain": round(long_done),
            "estimated_tax": round(tax_so_far),
            "tax_free_long_term_allowance_left": round(allowance_left),
        },
        "holdings": sorted(rows, key=lambda r: -r["tax_if_all_sold_now"]),
        "opportunities": {
            "long_term_gains_available": [
                {"symbol": r["symbol"], "gain": r["long_term_gain"]}
                for r in sorted(equity, key=lambda r: -r["long_term_gain"]) if r["long_term_gain"] > 0
            ],
            "losses_available": [
                {"symbol": r["symbol"], "short_term": min(0, r["short_term_gain"]),
                 "long_term": min(0, r["long_term_gain"])}
                for r in equity if r["short_term_gain"] < 0 or r["long_term_gain"] < 0
            ],
            "worth_waiting": sorted(
                (
                    {"symbol": r["symbol"], "from": r["all_gains_long_term_from"],
                     "tax_saved": r["tax_saved_by_waiting"]}
                    for r in equity if r.get("tax_saved_by_waiting", 0) >= 100
                ),
                key=lambda r: r["from"],
            ),
        },
        "could_not_work_out": unclear,
        "assumptions": (
            "Equity: 20% short-term, 12.5% long-term above Rs 1.25 lakh a year, plus 4% cess. "
            "Leaves out surcharge, brokerage, losses carried forward from earlier years and "
            "anything sold through another broker. An estimate, not a tax return."
        ),
    }
    # Sales whose purchase is missing: the report starts too late, or the shares
    # came another way. Their gains are unknown, so this year's totals are too.
    if unmatched:
        this_year_too = {
            t["isin"] for t in trades
            if t["side"] == "SELL" and t["isin"] in unmatched and t["date"] >= start
        }
        out["history_gap"] = {
            "companies_sold_without_a_purchase": len(unmatched),
            "of_which_sold_this_year": len(this_year_too),
            "report_starts": min(t["date"] for t in trades).isoformat(),
            "what_to_do": (
                "Download the order history again from before the very first purchase. Until "
                "then, this year's gains so far and the allowance left are not reliable."
            ),
        }
        if this_year_too:
            out["sold_this_year"]["complete"] = False
    if selling:
        unknown = [s for s in selling if s not in {h["symbol"] for h in holdings}]
        tax = equity_tax(short_done + sale_short, long_done + sale_long) - tax_so_far
        out["this_sale"] = {
            "short_term_gain": round(sale_short),
            "long_term_gain": round(sale_long),
            "extra_tax": round(tax),
            "not_included": sorted(set(sale_problems + unknown)),
        }
    return out
