"""Evidence for stock ideas: a whole-market screen and side-by-side research.

``find_stocks`` starts from the Nifty 500, not from names anyone thought of, and
drops companies that fail basic health checks before ranking the rest.
``research_stocks`` puts chosen companies through the same checks.

The score is a transparent sum of published figures. How far a price has fallen
is not an input: a fall shows up as a weaker trend and, past a point, a red flag.
"""
from __future__ import annotations

import math
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from statistics import median
from typing import Any

import httpx

from pennywise.analytics.risk import analyze_portfolio
from pennywise.connectors.broker import BrokerError
from pennywise.listings import apply_listing, nse500

FINANCIAL = "Financial Services"
MIN_ANALYSTS = 5
_info_cache: dict[str, tuple[date, dict | None]] = {}


class ResearchError(BrokerError):
    """Research couldn't be done; the message is safe to show."""


# ── facts ─────────────────────────────────────────────────────────────


def _num(value: Any) -> float | None:
    return float(value) if isinstance(value, (int, float)) and math.isfinite(value) else None


def _pct(value: float | None, digits: int = 1) -> float | None:
    return round(100 * value, digits) if value is not None else None


def _day(timestamp: Any) -> str | None:
    """Date in India for a Unix timestamp."""
    seconds = _num(timestamp)
    if not seconds:
        return None
    return datetime.fromtimestamp(seconds, timezone(timedelta(hours=5.5))).date().isoformat()


def _info(symbol: str) -> dict | None:
    """Yahoo's company record, cached for the day. None when unavailable."""
    import yfinance as yf

    hit = _info_cache.get(symbol)
    if hit and hit[0] == date.today():
        return hit[1]
    try:
        info = yf.Ticker(f"{symbol}.NS").info
    except Exception:  # yfinance raises many unrelated types; one gap is not fatal
        return None
    info = info if info and _num(info.get("currentPrice")) else None
    _info_cache[symbol] = (date.today(), info)
    return info


def _facts(symbol: str, info: dict, listing: dict | None) -> dict:
    price = _num(info.get("currentPrice"))
    high, avg200 = _num(info.get("fiftyTwoWeekHigh")), _num(info.get("twoHundredDayAverage"))
    avg50, target = _num(info.get("fiftyDayAverage")), _num(info.get("targetMeanPrice"))
    analysts = int(_num(info.get("numberOfAnalystOpinions")) or 0)
    debt = _num(info.get("debtToEquity"))
    cash = _num(info.get("freeCashflow"))
    results = _num(info.get("earningsTimestampStart"))
    if results and results < time.time():
        results = None
    sector = listing["sector"] if listing else info.get("sector")
    financial = sector == FINANCIAL
    return {
        "symbol": symbol,
        "name": info.get("longName") or symbol,
        "sector": sector,
        "size": listing["market_cap_bucket"] if listing else None,
        "price": price,
        "price_as_of": _day(info.get("regularMarketTime")),
        "fundamentals": {
            "pe": _round(info.get("trailingPE")),
            "forward_pe": _round(info.get("forwardPE")),
            "return_on_equity_pct": _pct(_num(info.get("returnOnEquity"))),
            "net_margin_pct": _pct(_num(info.get("profitMargins"))),
            "profit_growth_yoy_pct": _pct(_num(info.get("earningsGrowth"))),
            "sales_growth_yoy_pct": _pct(_num(info.get("revenueGrowth"))),
            # Lenders borrow to lend, so debt and cash flow say nothing there.
            "debt_to_equity": None if financial or debt is None else round(debt / 100, 2),
            "free_cash_flow_positive": None if financial or cash is None else cash > 0,
            "dividend_yield_pct": _round(info.get("dividendYield")),
        },
        "analysts": {
            "count": analysts,
            "rating_1_buy_5_sell": _round(info.get("recommendationMean")),
            "average_target": target,
            "lowest_target": _num(info.get("targetLowPrice")),
            "highest_target": _num(info.get("targetHighPrice")),
            "target_vs_price_pct": _pct(target / price - 1) if target and price else None,
        },
        "trend": {
            "vs_200_day_average_pct": _pct(price / avg200 - 1) if avg200 and price else None,
            "short_above_long_average": avg50 > avg200 if avg50 and avg200 else None,
            "below_year_high_pct": _pct(1 - price / high) if high and price else None,
        },
        "next_results": {
            "date": _day(results),
            "estimated": bool(info.get("isEarningsDateEstimate", True)),
        } if results else None,
    }


def _round(value: Any) -> float | None:
    value = _num(value)
    return round(value, 2) if value is not None else None


# ── judgement ─────────────────────────────────────────────────────────


NO_RETURN_FIGURE = "return on shareholders' money isn't reported"
LOW_RETURN = "earns under 10% on shareholders' money"
HIGH_DEBT = "debt more than twice shareholders' money (it may include a lending arm)"


def disqualified(f: dict) -> list[str]:
    """Reasons a company is not worth shortlisting, however cheap it looks."""
    fu, an, tr = f["fundamentals"], f["analysts"], f["trend"]
    out = []
    if fu["pe"] is None or fu["pe"] <= 0:
        out.append("no current profit")
    if fu["return_on_equity_pct"] is None:
        out.append(NO_RETURN_FIGURE)
    elif fu["return_on_equity_pct"] < 10:
        out.append(LOW_RETURN)
    if fu["profit_growth_yoy_pct"] is not None and fu["profit_growth_yoy_pct"] < -20:
        out.append("latest quarterly profit down more than 20%")
    if (fu["debt_to_equity"] or 0) > 2:
        out.append(HIGH_DEBT)
    if an["count"] < MIN_ANALYSTS:
        out.append(f"fewer than {MIN_ANALYSTS} analysts cover it")
    elif (an["rating_1_buy_5_sell"] or 0) > 3:
        out.append("analysts on average lean towards selling")
    if tr["vs_200_day_average_pct"] is not None and tr["vs_200_day_average_pct"] < -20:
        out.append("still falling hard: over 20% below its 200-day average")
    return out


def red_flags(f: dict) -> list[str]:
    """Things to look into before relying on a company's score."""
    fu, an, tr = f["fundamentals"], f["analysts"], f["trend"]
    out = []
    if fu["profit_growth_yoy_pct"] is not None and -20 <= fu["profit_growth_yoy_pct"] < 0:
        out.append("latest quarterly profit fell")
    if (fu["profit_growth_yoy_pct"] or 0) > 100:
        out.append("profit more than doubled; check for a one-off or a weak year before")
    if fu["free_cash_flow_positive"] is False:
        out.append("spent more cash than it generated over the last year")
    if (fu["debt_to_equity"] or 0) > 1:
        out.append("debt is larger than shareholders' money")
    if (fu["pe"] or 0) > 50:
        out.append("expensive: over 50 times earnings")
    if tr["vs_200_day_average_pct"] is not None and tr["vs_200_day_average_pct"] < 0:
        out.append("trading below its 200-day average")
    if (tr["below_year_high_pct"] or 0) > 35:
        out.append("more than 35% below its year high; find out why before anything else")
    if an["target_vs_price_pct"] is not None and an["target_vs_price_pct"] < 0:
        out.append("already above the average analyst target")
    if f["next_results"]:
        days = (date.fromisoformat(f["next_results"]["date"]) - date.today()).days
        if days <= 21:
            out.append(f"results due in about {days} days, which can move the price sharply")
    return out


def _scale(value: float | None, worst: float, best: float) -> float | None:
    if value is None:
        return None
    return min(1.0, max(0.0, (value - worst) / (best - worst)))


def score(f: dict, sector_pe: float | None) -> dict:
    """0-100 from the figures that exist, plus how much of the picture that is."""
    fu, an, tr = f["fundamentals"], f["analysts"], f["trend"]
    covered = an["count"] >= MIN_ANALYSTS
    fpe, pe = fu["forward_pe"], fu["pe"]
    cash, up = fu["free_cash_flow_positive"], tr["short_above_long_average"]
    parts = {
        "quality": [
            (15, _scale(fu["return_on_equity_pct"], 8, 25)),
            (10, _scale(fu["debt_to_equity"], 1.5, 0)),
            (5, None if cash is None else float(cash)),
        ],
        "growth": [
            (15, _scale(fu["profit_growth_yoy_pct"], -10, 30)),
            (10, _scale(fu["sales_growth_yoy_pct"], 0, 25)),
        ],
        "value": [
            (12, _scale(fpe / sector_pe, 1.5, 0.6) if fpe and fpe > 0 and sector_pe else None),
            (8, _scale(pe / fpe - 1, 0, 0.3) if pe and fpe and fpe > 0 else None),
        ],
        "analysts": [
            (11, _scale(an["rating_1_buy_5_sell"], 3, 1.5) if covered else None),
            (4, _scale(an["target_vs_price_pct"], 0, 25) if covered else None),
        ],
        "trend": [
            (5, _scale(tr["vs_200_day_average_pct"], -10, 10)),
            (5, None if up is None else float(up)),
        ],
    }
    # Debt and cash flow don't apply to lenders, so they aren't "missing" there.
    applicable = 85 if f["sector"] == FINANCIAL else 100
    known = sum(w for items in parts.values() for w, v in items if v is not None)
    earned = sum(w * v for items in parts.values() for w, v in items if v is not None)
    return {
        "total": round(100 * earned / known) if known else None,
        "out_of_100_by_part": {
            name: round(100 * sum(w * v for w, v in items if v is not None) / weight)
            if (weight := sum(w for w, v in items if v is not None)) else None
            for name, items in parts.items()
        },
        "data_coverage_pct": round(100 * known / applicable),
    }


# ── portfolio fit and cross-check ─────────────────────────────────────


def _weights(holdings: list[dict], f: dict) -> dict[str, float]:
    """This stock's, its sector's and its size group's share of the user's shares.

    Uses the same calculation as the portfolio view, so the numbers match it.
    """
    risk = analyze_portfolio(holdings)
    stocks = risk["stock_value"]
    own = sum(h["ltp"] * h["quantity"] for h in holdings if h["symbol"] == f["symbol"])
    return {
        "stock": _pct(own / stocks) if stocks else 0.0,
        "sector": _pct(risk["sector_weights"].get(f["sector"], 0.0)),
        "size": _pct(risk["market_cap_weights"].get(f["size"], 0.0)) if f["size"] else None,
    }


def _fit(f: dict, holdings: list[dict], amount: float | None) -> dict | None:
    priced = [apply_listing(dict(h)) for h in holdings if h.get("ltp") and h.get("quantity")]
    if not priced:
        return None
    out = {f"{k}_now_pct": v for k, v in _weights(priced, f).items()}
    if amount and f["price"]:
        shares = int(amount // f["price"])
        bought = {
            "symbol": f["symbol"], "quantity": shares, "avg_price": f["price"], "ltp": f["price"],
            "sector": f["sector"], "market_cap_bucket": f["size"],
        }
        after = _weights(priced + [bought], f) if shares else _weights(priced, f)
        out |= {"shares_for_amount": shares, **{f"{k}_after_pct": v for k, v in after.items()}}
    return out


def _fill_gaps(facts: dict[str, dict]) -> None:
    """Take return on equity from Screener where Yahoo has none.

    Yahoo leaves it out for many companies that close their books in December or
    listed recently, and its P/E for those can be far off too.
    """
    from pennywise.connectors.screener import ScreenerScraper

    missing = [f for f in facts.values() if f["fundamentals"]["return_on_equity_pct"] is None]
    if not missing:
        return
    with ScreenerScraper() as s:
        for f in missing:
            try:
                record = s.fetch(f["symbol"])
            except (httpx.HTTPError, ValueError):
                continue
            fu = f["fundamentals"]
            fu["return_on_equity_pct"] = record.roe
            if record.pe and (not fu["pe"] or not 0.5 < fu["pe"] / record.pe < 2):
                fu["pe"] = record.pe


def _cross_check(stocks: list[dict]) -> None:
    """Add Screener's multi-year view, and compare its P/E with Yahoo's.

    One strong quarter lifts the score, so the three-year record has to be seen
    next to it. Yahoo also mixes currencies for a few companies.
    """
    from pennywise.connectors.screener import ScreenerScraper

    with ScreenerScraper() as s:
        for f in stocks:
            try:
                record = s.fetch(f["symbol"])
            except (httpx.HTTPError, ValueError):
                f["red_flags"].append("could not be checked against Screener")
                continue
            ours, other = f["fundamentals"]["pe"], record.pe
            f["fundamentals"] |= {
                "pe_on_screener": other,
                "sales_growth_3y_pct": record.sales_growth_3y,
                "profit_growth_3y_pct": record.profit_growth_3y,
            }
            f["screener_concerns"] = record.concerns
            f["yearly_profit_crore"] = record.yearly_profit
            if record.profit_growth_3y is not None and record.profit_growth_3y < 5:
                f["red_flags"].append(
                    f"profit grew only {record.profit_growth_3y:g}% a year over three years, "
                    "so recent growth may not last"
                )
            if ours and other and abs(ours / other - 1) > 0.2:
                f["red_flags"].append(
                    f"sources disagree on price vs earnings ({ours} and {other}); "
                    "check the company's filing"
                )


def _gather(symbols: list[str]) -> dict[str, dict]:
    listings = nse500()
    with ThreadPoolExecutor(max_workers=8) as pool:
        infos = dict(zip(symbols, pool.map(_info, symbols)))
    return {s: _facts(s, i, listings.get(s)) for s, i in infos.items() if i}


def _judge(facts: dict[str, dict], sector_pe: dict[str, float]) -> None:
    for f in facts.values():
        f["score"] = score(f, sector_pe.get(f["sector"]))
        f["red_flags"] = red_flags(f)


def _sector_pe(facts: dict[str, dict]) -> dict[str, float]:
    by_sector: dict[str, list[float]] = {}
    for f in facts.values():
        fpe = f["fundamentals"]["forward_pe"]
        if fpe and fpe > 0:
            by_sector.setdefault(f["sector"], []).append(fpe)
    return {s: median(v) for s, v in by_sector.items() if len(v) >= 5}


# Sector medians from the last screen, so research scores use the same yardstick.
_last_sector_pe: dict[str, float] = {}


# ── public ────────────────────────────────────────────────────────────


def _healthy_symbols() -> set[str]:
    """NSE companies passing Yahoo's server-side checks, in one or two requests."""
    import yfinance as yf
    from yfinance import EquityQuery as Q

    query = Q("and", [
        Q("eq", ["exchange", "NSI"]),
        Q("gt", ["intradaymarketcap", 2e10]),
        Q("gt", ["returnonequity.lasttwelvemonths", 10]),
        Q("gt", ["netincome1yrgrowth.lasttwelvemonths", 0]),
        Q("btwn", ["peratio.lasttwelvemonths", 0, 70]),
    ])
    found: set[str] = set()
    try:
        while True:
            page = yf.screen(query, size=250, offset=len(found))
            quotes = page.get("quotes") or []
            before = len(found)
            found |= {q["symbol"].removesuffix(".NS") for q in quotes}
            if len(found) == before or len(found) >= (page.get("total") or 0):
                return found
    except Exception as e:
        raise ResearchError(
            "The market screen is unavailable right now (Yahoo Finance didn't answer). "
            "Try again in a few minutes."
        ) from e


def find_stocks(
    holdings: list[dict],
    *,
    amount: float | None = None,
    sector: str | None = None,
    size: str | None = None,
    count: int = 6,
) -> dict:
    held = {h.get("symbol") for h in holdings}
    pool = {
        s for s, r in nse500().items()
        if s not in held
        and (not sector or r["sector"] == sector)
        and (not size or r["market_cap_bucket"] == size)
    }
    healthy = sorted(pool & _healthy_symbols())
    facts = _gather(healthy)
    if healthy and len(facts) < 0.6 * len(healthy):
        raise ResearchError(
            "Yahoo Finance returned data for too few companies to rank them fairly. "
            "Try again in a few minutes."
        )
    sector_pe = _sector_pe(facts)
    _last_sector_pe.update(sector_pe)
    rejected: dict[str, int] = {}
    passed = {}
    for s, f in facts.items():
        reasons = disqualified(f)
        for r in reasons:
            rejected[r] = rejected.get(r, 0) + 1
        if not reasons:
            passed[s] = f
    _judge(passed, sector_pe)
    ranked = sorted(
        (f for f in passed.values() if f["score"]["data_coverage_pct"] >= 70),
        key=lambda f: -f["score"]["total"],
    )
    shortlist: list[dict] = []
    for f in ranked:
        # Without a requested sector, don't let one sector fill the list.
        if sector or sum(x["sector"] == f["sector"] for x in shortlist) < 2:
            shortlist.append(f)
        if len(shortlist) == count:
            break
    _cross_check(shortlist)
    for f in shortlist:
        f["portfolio_fit"] = _fit(f, holdings, amount)
    return {
        "how_it_was_chosen": {
            "started_from": len(pool),
            "profitable_and_growing": len(healthy),
            "with_enough_data": len(facts),
            "passed_every_health_check": len(passed),
            "why_others_were_dropped": dict(sorted(rejected.items(), key=lambda kv: -kv[1])),
            "shown": len(shortlist),
        },
        "stocks": shortlist,
        "next_step": "Call research_stocks on the best two to four, then check recent news.",
    }


def research_stocks(
    symbols: list[str], holdings: list[dict], *, amount: float | None = None
) -> dict:
    symbols = list(dict.fromkeys(s.strip().upper().removesuffix("-EQ") for s in symbols))
    facts = _gather(symbols)
    _fill_gaps(facts)
    _judge(facts, _last_sector_pe)
    _cross_check(list(facts.values()))
    trends, price_lines = _price_history(facts)
    for s, trend in trends.items():
        facts[s]["trend"] |= trend
    for f in facts.values():
        f["fails_health_checks"] = disqualified(f)
        f["portfolio_fit"] = _fit(f, holdings, amount)
    ranked = sorted(facts.values(), key=lambda f: -(f["score"]["total"] or 0))
    return {
        "stocks": ranked,
        "charts": {
            # Everything starts at 100, so lines can be compared directly.
            "price_vs_nifty_1y": price_lines,
            "yearly_profit_crore": [
                {"symbol": f["symbol"], **f["yearly_profit_crore"]}
                for f in ranked if f.get("yearly_profit_crore")
            ],
            "score_breakdown": [
                {"symbol": f["symbol"], **f["score"]["out_of_100_by_part"]} for f in ranked
            ],
            "analyst_targets": [
                {"symbol": f["symbol"], "price": f["price"], "lowest": f["analysts"]["lowest_target"],
                 "average": f["analysts"]["average_target"], "highest": f["analysts"]["highest_target"]}
                for f in ranked if f["analysts"]["average_target"]
            ],
            "portfolio_shift": [
                {"symbol": f["symbol"], "sector": f["sector"], "size": f["size"],
                 **{k: f["portfolio_fit"][k] for k in (
                     "sector_now_pct", "sector_after_pct", "size_now_pct", "size_after_pct")}}
                for f in ranked if (f["portfolio_fit"] or {}).get("shares_for_amount")
            ],
        },
        "not_found": [s for s in symbols if s not in facts],
        "not_covered_here": (
            "Recent news, management changes, legal issues and the reasons behind analyst "
            "ratings. Search the web for these before giving a view."
        ),
    }


def review_holdings(holdings: list[dict]) -> dict:
    """Every share the user owns through the same checks as a new idea.

    A loss is shown but never counts against a holding: what matters is whether
    the company still stands up. Too little data is its own answer, not a fail.
    """
    priced = [apply_listing(dict(h)) for h in holdings if h.get("ltp") and h.get("quantity")]
    risk = analyze_portfolio(priced)  # also labels each holding as a stock or a fund
    stocks = [h for h in priced if h["asset_class"] == "stock"]
    facts = _gather([h["symbol"] for h in stocks])
    if stocks and len(facts) < 0.6 * len(stocks):
        raise ResearchError(
            "Yahoo Finance returned data for too few of your companies to review them fairly. "
            "Try again in a few minutes."
        )
    _fill_gaps(facts)
    _judge(facts, _last_sector_pe)
    rows = []
    for h in stocks:
        value = h["ltp"] * h["quantity"]
        avg = h.get("avg_price")
        row = {
            "symbol": h["symbol"],
            "value": round(value),
            "share_of_stocks_pct": _pct(value / risk["stock_value"]),
            "gain": round(value - avg * h["quantity"]) if avg else None,
            "gain_pct": _pct(h["ltp"] / avg - 1) if avg else None,
        }
        f = facts.get(h["symbol"])
        if f is None or f["analysts"]["count"] < MIN_ANALYSTS or (
            f["fundamentals"]["pe"] is None and f["fundamentals"]["return_on_equity_pct"] is None
        ):
            row |= {"verdict": "not enough data", "reasons": [
                "too little published data or analyst coverage to judge from figures alone"
            ]}
        else:
            reasons = [r for r in disqualified(f) if r != NO_RETURN_FIGURE]
            flags = f["red_flags"]
            # Low returns or high debt alone are often just the kind of business.
            serious = len(reasons) > 1 or any(r not in (LOW_RETURN, HIGH_DEBT) for r in reasons)
            row |= {
                "verdict": "look closely" if serious
                else "watch" if reasons or len(flags) >= 2 else "holds up",
                "reasons": reasons or flags,
                "score": f["score"]["total"],
                "profit_growth_yoy_pct": f["fundamentals"]["profit_growth_yoy_pct"],
                "return_on_equity_pct": f["fundamentals"]["return_on_equity_pct"],
                "target_vs_price_pct": f["analysts"]["target_vs_price_pct"],
                "next_results": f["next_results"],
            }
        rows.append(row)
    order = {"look closely": 0, "not enough data": 1, "watch": 2, "holds up": 3}
    rows.sort(key=lambda r: (order[r["verdict"]], -r["value"]))
    return {
        "stocks": rows,
        "not_reviewed": [
            {"symbol": h["symbol"], "kind": h["asset_class"]}
            for h in priced if h["asset_class"] != "stock"
        ],
        "next_step": (
            "Call research_stocks on the 'look closely' ones and search recent news on those and "
            "on 'not enough data'. Then call tax_check before suggesting any sale."
        ),
    }


def _price_history(facts: dict[str, dict]) -> tuple[dict[str, dict], list[dict]]:
    """Trend figures per symbol, and weekly lines rebased to 100 with the Nifty 50.
    Both are empty if price history fails.

    Yahoo's daily history can run a session behind its quotes, so the latest quote
    is added to the end.
    """
    import pandas as pd
    import yfinance as yf

    from pennywise.connectors.yfinance_client import _compute_technicals

    symbols = list(facts)
    if not symbols:
        return {}, []

    def up_to_date(close, price: float | None, day: str | None):
        if price and day and pd.Timestamp(day) > close.index[-1]:
            return pd.concat([close, pd.Series([price], index=[pd.Timestamp(day)])])
        return close
    try:
        df = yf.download(
            [f"{s}.NS" for s in symbols] + ["^NSEI"], period="1y", progress=False,
            auto_adjust=True, group_by="ticker", threads=True,
        )
        nifty = df["^NSEI"]["Close"].dropna()
    except Exception:
        return {}, []
    if nifty.empty:
        return {}, []
    try:
        quote = yf.Ticker("^NSEI").info
        nifty = up_to_date(nifty, _num(quote.get("regularMarketPrice")), _day(quote.get("regularMarketTime")))
    except Exception:
        pass  # the comparison still works, one session behind

    def change(close, days: int) -> float | None:
        return _pct(float(close.iloc[-1] / close.iloc[-days - 1] - 1)) if len(close) > days else None

    out: dict[str, dict] = {}
    lines = {"NIFTY 50": nifty}
    for s in symbols:
        try:
            close = df[f"{s}.NS"]["Close"].dropna()
        except KeyError:
            continue
        if close.empty:
            continue
        close = up_to_date(close, facts[s]["price"], facts[s]["price_as_of"])
        lines[s] = close
        out[s] = {
            "rsi_14": _round(_compute_technicals(s, close).rsi_14),
            "return_3m_pct": change(close, 63),
            "nifty_3m_pct": change(nifty, 63),
            "return_1y_pct": _pct(float(close.iloc[-1] / close.iloc[0] - 1)),
            "nifty_1y_pct": _pct(float(nifty.iloc[-1] / nifty.iloc[0] - 1)),
            "prices_as_of": close.index[-1].date().isoformat(),
        }
    rows: dict[str, dict] = {}
    for name, close in lines.items():
        weekly = close.resample("W-FRI").last().dropna()
        for day, value in weekly.items():
            # Weeks are labelled by their Friday; the current one isn't over yet.
            key = min(day, close.index[-1]).date().isoformat()
            rows.setdefault(key, {"week": key})[name] = round(100 * value / weekly.iloc[0], 1)
    return out, [rows[k] for k in sorted(rows)]
