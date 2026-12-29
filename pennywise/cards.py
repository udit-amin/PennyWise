"""Short summary tables in Markdown.

Not a replacement for charts. In a Claude Project only text travels from a thread to
the main chat, so these carry the exact numbers for it to show and draw from.
"""
from __future__ import annotations

_SIZES = {"large_cap": "Large companies", "mid_cap": "Mid-size", "small_cap": "Small",
          "unknown": "Not classified"}


def rupees(value: float) -> str:
    """₹ with Indian grouping: 1234567 -> ₹12,34,567."""
    digits = str(abs(round(value)))
    head, tail = digits[:-3], digits[-3:]
    groups = []
    while head:
        groups.insert(0, head[-2:])
        head = head[:-2]
    return f"{'-' if round(value) < 0 else ''}₹{','.join([*groups, tail])}"


def _signed(value: float | None, digits: int = 0) -> str:
    return "–" if value is None else f"{value:+.{digits}f}%"


def _plain(value: float | None, suffix: str = "") -> str:
    return "–" if value is None else f"{value:g}{suffix}"


def portfolio_card(charts: dict) -> str:
    sizes = " · ".join(
        f"{_SIZES.get(r['label'], r['label'])} {r['weight_pct']:.0f}%" for r in charts["by_market_cap"]
    )
    lines = [
        f"**Your portfolio: {rupees(charts['total_value'])}** "
        f"({_signed(charts['total_pnl_pct'], 1)}, {rupees(charts['total_pnl'])})",
        "",
        "| | |",
        "|---|---|",
        f"| Company size | {sizes} |",
        "| Biggest holdings | "
        + " · ".join(f"{r['symbol']} {r['weight_pct']:.1f}%" for r in charts["holdings"][:5]) + " |",
    ]
    for title, key in (("Biggest gains", "biggest_gains"), ("Biggest losses", "biggest_losses")):
        if charts[key]:
            moves = " · ".join(
                f"{r['symbol']} {rupees(r['pnl'])} ({_signed(r['pnl_pct'])})" for r in charts[key][:3]
            )
            lines.append(f"| {title} | {moves} |")
    return "\n".join(lines)


def _trend_table(weeks: list[dict], symbols: list[str]) -> list[str]:
    """About one row a month, so a line chart can be drawn from the card alone."""
    names = [n for n in ["NIFTY 50", *symbols] if any(n in w for w in weeks)]
    if len(names) < 2:
        return []
    rows = weeks[::-1][::4][::-1]
    if rows[0] is not weeks[0]:
        rows.insert(0, weeks[0])
    return [
        "", "**Price over the last year (start = 100)**", "",
        f"| Week of | {' | '.join(names)} |", f"|{'---|' * (len(names) + 1)}",
        *(f"| {w['week']} | {' | '.join(_plain(w.get(n)) for n in names)} |" for w in rows),
    ]


def _profit_table(stocks: list[dict]) -> list[str]:
    known = [f for f in stocks if f.get("yearly_profit_crore")]
    years = sorted({y for f in known for y in f["yearly_profit_crore"]})
    if not known or len(years) < 2:
        return []
    return [
        "", "**Net profit by financial year (₹ crore)**", "",
        f"| Year | {' | '.join(f['symbol'] for f in known)} |", f"|{'---|' * (len(known) + 1)}",
        *(
            f"| {y} | " + " | ".join(
                f"{v:,.0f}" if (v := f["yearly_profit_crore"].get(y)) is not None else "–"
                for f in known
            ) + " |" for y in years
        ),
    ]


def comparison_card(
    stocks: list[dict], amount: float | None, weeks: list[dict] | None = None
) -> str:
    """One row per stock, best score first, with what would argue against it."""
    if not stocks:
        return ""
    stocks = stocks[:4]  # more than this is a list, not a comparison
    lines = [
        "| Stock | Score | Price ÷ earnings | Return on equity | Profit growth: quarter / 3 yrs "
        "| Analyst target | 3 months vs Nifty | Health checks |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for f in stocks:
        fu, tr, an = f["fundamentals"], f["trend"], f["analysts"]
        ours, nifty = tr.get("return_3m_pct"), tr.get("nifty_3m_pct")
        total = f["score"]["total"]
        fails = len(f.get("fails_health_checks", []))
        versus = f"{_signed(ours)} vs {_signed(nifty)}" if ours is not None else "–"
        lines.append(
            f"| **{f['symbol']}** | {_plain(total)} | {_plain(fu['pe'])} "
            f"| {_plain(fu['return_on_equity_pct'], '%')} "
            f"| {_signed(fu['profit_growth_yoy_pct'])} / {_signed(fu.get('profit_growth_3y_pct'))} "
            f"| {_signed(an['target_vs_price_pct'])} ({an['count']}) | {versus} "
            f"| {'Passes' if not fails else f'Fails {fails}'} |"
        )
    against = [
        (f["symbol"], reasons) for f in stocks
        if (reasons := (f.get("fails_health_checks", []) + f["red_flags"])[:2])
    ]
    if against:
        lines += ["", "**Watch out for**", ""]
        lines += [f"- **{symbol}:** {'; '.join(reasons)}" for symbol, reasons in against]
    shifts = [f for f in stocks if (f.get("portfolio_fit") or {}).get("shares_for_amount")]
    if amount and shifts:
        lines += [
            "", f"| If you put {rupees(amount)} into | Shares | Its share of your stocks | Its sector |",
            "|---|---|---|---|",
        ]
        for f in shifts:
            fit = f["portfolio_fit"]
            lines.append(
                f"| {f['symbol']} | {fit['shares_for_amount']} "
                f"| {fit['stock_now_pct']:g}% → {fit['stock_after_pct']:g}% "
                f"| {f['sector']}: {fit['sector_now_pct']:g}% → {fit['sector_after_pct']:g}% |"
            )
    lines += _profit_table(stocks)
    lines += _trend_table(weeks or [], [f["symbol"] for f in stocks])
    days = sorted({f["price_as_of"] for f in stocks if f.get("price_as_of")})
    if days:
        lines += ["", f"Prices as of {days[-1]}. The score sorts evidence; it doesn't predict returns."]
    return "\n".join(lines)


def review_card(review: dict) -> str:
    """The holdings that need attention; the rest are only counted."""
    rows = review["stocks"]
    attention = [r for r in rows if r["verdict"] in ("look closely", "not enough data")]
    counts = " · ".join(
        f"{n} {verdict}" for verdict in ("holds up", "watch", "look closely", "not enough data")
        if (n := sum(r["verdict"] == verdict for r in rows))
    )
    lines = [f"**{len(rows)} shares checked:** {counts}"]
    if attention:
        lines += ["", "| Share | Value | Gain or loss | Check | Why |", "|---|---|---|---|---|"]
        for r in attention:
            gain = f"{rupees(r['gain'])} ({_signed(r['gain_pct'])})" if r["gain"] is not None else "–"
            lines.append(
                f"| {r['symbol']} | {rupees(r['value'])} | {gain} | {r['verdict'].capitalize()} "
                f"| {'; '.join(r['reasons'][:2])} |"
            )
    return "\n".join(lines)


def tax_card(report: dict) -> str:
    done = report["sold_this_year"]
    lines = [
        f"**Tax year {report['tax_year']}** · sold so far: {rupees(done['short_term_gain'])} "
        f"short-term, {rupees(done['long_term_gain'])} long-term · "
        f"{rupees(done['tax_free_long_term_allowance_left'])} of long-term gains still tax-free",
    ]
    if gap := report.get("history_gap"):
        lines += [
            "", f"⚠️ The order history starts on {gap['report_starts']}, too late for "
            f"{gap['companies_sold_without_a_purchase']} companies you have sold "
            f"({gap['of_which_sold_this_year']} of them this tax year). The totals above are "
            "incomplete. Download it again from before your first purchase.",
        ]
    if sale := report.get("this_sale"):
        lines += [
            "", "| This sale | Amount |", "|---|---|",
            f"| Short-term gain (20%) | {rupees(sale['short_term_gain'])} |",
            f"| Long-term gain (12.5% above the allowance) | {rupees(sale['long_term_gain'])} |",
            f"| **Extra tax, about** | **{rupees(sale['extra_tax'])}** |",
        ]
        if sale["not_included"]:
            lines += ["", f"Not included, needs checking: {', '.join(sale['not_included'])}"]
    if waiting := report["opportunities"]["worth_waiting"][:5]:
        lines += ["", "| Waiting would cut the tax | All long-term from | Tax saved, about |",
                  "|---|---|---|"]
        lines += [f"| {w['symbol']} | {w['from']} | {rupees(w['tax_saved'])} |" for w in waiting]
    if report["could_not_work_out"]:
        names = ", ".join(u["symbol"] for u in report["could_not_work_out"])
        lines += ["", f"Couldn't work out: {names}"]
    return "\n".join(lines)


def plan_card(plan: dict) -> str:
    steps = [s for s in plan["steps"] if s["status"] != "skipped"]
    if not steps:
        return "No plan saved yet."
    lines = ["| # | Step | Progress | When | Only if |", "|---|---|---|---|---|"]
    for s in steps:
        when = " to ".join(d for d in (s.get("not_before"), s.get("by")) if d) or "any time"
        state = {"done": "Done", "to do": "To do"}.get(
            s["status"], f"{_plain(s['filled'])} of {_plain(s['quantity'])} done"
        )
        if s.get("timing") in ("overdue", "now") and s["status"] != "done":
            state += f" ({s['timing']})"
        lines.append(
            f"| {s['id']} | {s['side'].capitalize()} {_plain(s['quantity'])} {s['symbol']} "
            f"| {state} | {when} | {s.get('condition') or '–'} |"
        )
    if plan["trades_today"]:
        lines += ["", "**Confirmed by your broker today:** " + "; ".join(
            f"{'bought' if t['side'] == 'BUY' else 'sold'} {_plain(t['quantity'])} {t['symbol']} "
            f"at ₹{t['price']:,.2f}" for t in plan["trades_today"]
        )]
    return "\n".join(lines)
