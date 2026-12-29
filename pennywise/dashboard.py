"""One designed page showing the whole portfolio, drawn by PennyWise itself.

A single file with no outside links, kept on the user's computer and opened in their
browser. The form follows the question: big numbers for "how am I doing", donuts for a
few parts of a whole, red and green bars from a centre line for gains and losses, small
bars in a table for longer lists, and lines for trends.
"""
from __future__ import annotations

import math
from datetime import date
from html import escape
from pathlib import Path

from pennywise.cards import rupees

_KINDS = {"stock": "Shares", "mutual_fund": "Mutual funds", "gold_silver": "Gold and silver",
          "etf": "Index funds", "unknown": "Other"}
_SIZES = {"large_cap": "Large", "mid_cap": "Mid-size", "small_cap": "Small",
          "unknown": "Not classified"}

_CSS = """
:root{--bg:#fff;--card:#f7f7f6;--ink:#1a1a1a;--soft:#666;--line:#e7e7e7;--axis:#c2c2c2;
--c1:#257de0;--c2:#f47230;--c3:#00b894;--c4:#f2a600;--up:#1d8a46;--down:#c93f3a;--warn:#8a5a00;--tint:#eaf2fc}
@media(prefers-color-scheme:dark){:root{--bg:#191919;--card:#222;--ink:#efefef;--soft:#a3a3a3;
--line:#303030;--axis:#474747;--c1:#338ced;--c2:#e76624;--c3:#00a888;--c4:#d28e05;--up:#35a862;
--down:#e06560;--warn:#e0ad4a;--tint:#1d2a3a}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);
font:16px/1.55 system-ui,-apple-system,"Segoe UI",sans-serif;font-variant-numeric:tabular-nums}
main{max-width:1000px;margin:0 auto;padding:36px 20px 64px}h1{font-size:15px;font-weight:500;
color:var(--soft);margin:0}h2{font-size:19px;font-weight:600;margin:48px 0 14px}
.hero{font-size:52px;font-weight:600;letter-spacing:-.02em;line-height:1.1;margin:6px 0 4px}
.up{color:var(--up)}.down{color:var(--down)}.soft{color:var(--soft)}.small{font-size:14px}
.tiles{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:12px;margin-top:24px}
.tile{background:var(--card);border-radius:10px;padding:14px 16px}.tile span{display:block;
font-size:13px;color:var(--soft)}.tile b{font-size:18px;font-weight:600}
.n+td:not(.n),.n+th:not(.n){padding-left:18px}
.two{display:grid;grid-template-columns:repeat(auto-fit,minmax(300px,1fr));gap:28px}
.donut{display:flex;align-items:center;gap:22px}.key{list-style:none;margin:0;padding:0;font-size:15px}
.key li{padding:2px 0}.key i{display:inline-block;width:11px;height:11px;border-radius:3px;margin-right:8px}
.wrap{overflow-x:auto}table{border-collapse:collapse;width:100%;font-size:15px}
th{font-weight:500;color:var(--soft);text-align:left;font-size:13px}th,td{padding:9px 10px 9px 0;
border-bottom:1px solid var(--line);vertical-align:middle}.n{text-align:right;white-space:nowrap}
.mini{height:8px;border-radius:0 4px 4px 0;background:var(--c1);min-width:2px}
.gl{display:grid;grid-template-columns:minmax(90px,130px) 1fr minmax(130px,auto);gap:12px;
align-items:center;font-size:15px;padding:4px 0}.track{position:relative;height:18px}
.track:before{content:"";position:absolute;left:50%;top:-5px;bottom:-5px;width:1px;background:var(--axis)}
.track div{position:absolute;height:18px}.pos{left:50%;background:var(--up);border-radius:0 4px 4px 0}
.neg{right:50%;background:var(--down);border-radius:4px 0 0 4px}
.tag{display:inline-block;font-size:13px;border-radius:6px;padding:2px 9px;background:var(--card);
white-space:nowrap}.tag.now{background:var(--tint);color:var(--c1);font-weight:600}
.tag.done{color:var(--up);font-weight:600}.tag.overdue{color:var(--down);font-weight:600}
.prog{height:6px;border-radius:3px;background:var(--line);width:110px;margin-top:5px;overflow:hidden}
.prog div{height:100%;background:var(--up)}.note{background:var(--tint);border-radius:10px;
padding:12px 16px;font-size:15px;margin:0 0 16px}svg text{fill:var(--soft);font-size:13px}
footer{margin-top:56px;padding-top:16px;border-top:1px solid var(--line);font-size:14px;color:var(--soft)}
@media(max-width:560px){.hero{font-size:40px}.gl{grid-template-columns:84px 1fr 104px;font-size:13px}}
"""


def _signed(value: float | None, digits: int = 1) -> str:
    return "–" if value is None else f"{value:+.{digits}f}%"


def _plus(value: float) -> str:
    return ("+" if value > 0 else "") + rupees(value)


def _day(iso: str) -> str:
    d = date.fromisoformat(iso)
    return f"{d.day} {d:%b %Y}"


def _when(step: dict) -> str:
    start, end = step.get("not_before"), step.get("by")
    if start and end:
        return f"{_day(start)} to {_day(end)}"
    return f"From {_day(start)}" if start else f"By {_day(end)}" if end else "Any time"


def _tone(value: float | None) -> str:
    return "" if not value else "up" if value > 0 else "down"


def _donut(title: str, parts: list[tuple[str, float]]) -> str:
    """Up to four slices; anything smaller is folded into the last one."""
    parts = [(n, v) for n, v in parts if v > 0]
    if len(parts) > 4:
        parts = parts[:3] + [("Other", sum(v for _, v in parts[3:]))]
    total = sum(v for _, v in parts)
    if not total:
        return ""
    radius, width = 50, 22
    around = 2 * math.pi * radius
    gap = 2.5 if len(parts) > 1 else 0
    arcs, at = [], 0.0
    for i, (name, value) in enumerate(parts, 1):
        length = around * value / total
        arcs.append(
            f'<circle r="{radius}" fill="none" stroke="var(--c{i})" stroke-width="{width}" '
            f'stroke-dasharray="{max(length - gap, 0.8):.2f} {around:.2f}" '
            f'stroke-dashoffset="{-at:.2f}" transform="rotate(-90)">'
            f"<title>{escape(name)} {value:.1f}%</title></circle>"
        )
        at += length
    label = f"{title}: " + ", ".join(f"{n} {v:.1f}%" for n, v in parts)
    key = "".join(
        f'<li><i style="background:var(--c{i})"></i>{escape(n)} <b>{v:.0f}%</b></li>'
        for i, (n, v) in enumerate(parts, 1)
    )
    return (
        f'<div class="donut"><svg viewBox="-64 -64 128 128" width="140" role="img" '
        f'aria-label="{escape(label)}">{"".join(arcs)}</svg><div><b>{escape(title)}</b>'
        f'<ul class="key">{key}</ul></div></div>'
    )


def _gains(charts: dict) -> str:
    rows = charts["biggest_gains"] + charts["biggest_losses"][::-1]
    if not rows:
        return ""
    largest = max(abs(r["pnl"]) for r in rows)
    out = "".join(
        f'<div class="gl"><span>{escape(r["symbol"])}</span><div class="track"><div '
        f'class="{"pos" if r["pnl"] > 0 else "neg"}" style="width:{50 * abs(r["pnl"]) / largest:.1f}%">'
        f'</div></div><span class="n">{_plus(r["pnl"])} '
        f'<span class="{_tone(r["pnl"])}">{_signed(r["pnl_pct"], 0)}</span></span></div>'
        for r in rows
    )
    return f"<h2>What made and lost you money</h2>{out}"


def _bars(title: str, note: str, rows: list[tuple[str, float]]) -> str:
    if not rows:
        return ""
    largest = max(v for _, v in rows)
    body = "".join(
        f'<tr><td>{escape(n)}</td><td class="n">{v:.1f}%</td><td style="width:55%">'
        f'<div class="mini" style="width:{100 * v / largest:.1f}%"></div></td></tr>'
        for n, v in rows
    )
    return f'<h2>{escape(title)}</h2><p class="soft small">{escape(note)}</p><table>{body}</table>'


def _tracker(plan: dict | None) -> str:
    if not plan or not (plan["steps"] or plan["trades_today"]):
        return ""
    today = "".join(
        f"<div>{'Bought' if t['side'] == 'BUY' else 'Sold'} <b>{t['quantity']:g} "
        f"{escape(t['symbol'])}</b> at ₹{t['price']:,.2f} on {escape(t['broker'].title())}</div>"
        for t in plan["trades_today"]
    )
    rows = ""
    for s in plan["steps"]:
        if s["status"] == "done":
            state, tag = "Done", "done"
        elif s["status"] == "skipped":
            state, tag = "Skipped", ""
        else:
            tag = s.get("timing", "")
            state = {"now": "Ready", "waiting": "Waiting", "overdue": "Overdue"}.get(tag, "To do")
        when = _when(s)
        share = min(100, 100 * s["filled"] / s["quantity"])
        note = f'<div class="soft small">{escape(s["note"])}</div>' if s.get("note") else ""
        rows += (
            f"<tr><td><b>{s['side'].capitalize()} {s['quantity']:g} {escape(s['symbol'])}</b>{note}</td>"
            f'<td><span class="tag {tag}">{state}</span></td>'
            f'<td>{s["filled"]:g} of {s["quantity"]:g}<div class="prog"><div '
            f'style="width:{share:.0f}%"></div></div></td>'
            f"<td>{escape(when)}</td><td>{escape(s.get('condition') or '–')}</td></tr>"
        )
    table = (
        '<div class="wrap"><table><tr><th>Step</th><th>Status</th><th>Progress</th><th>When</th>'
        f"<th>Only if</th></tr>{rows}</table></div>" if rows else ""
    )
    confirmed = f'<div class="note">Confirmed by your broker today{today}</div>' if today else ""
    return f"<h2>Your plan</h2>{confirmed}{table}"


def _lines(weeks: list[dict], names: list[str]) -> str:
    """Prices rebased to 100, named at the line ends, with the Nifty dashed and grey."""
    names = [n for n in names if any(n in w for w in weeks)][:4]
    if len(weeks) < 2 or not names:
        return ""
    width, height, left, right, top, bottom = 960, 340, 44, 150, 14, 34
    values = [w[n] for w in weeks for n in [*names, "NIFTY 50"] if n in w]
    low, high = min(values), max(values)
    pad = (high - low) * 0.06 or 1
    low, high = low - pad, high + pad

    def x(i: int) -> float:
        return left + (width - left - right) * i / (len(weeks) - 1)

    def y(v: float) -> float:
        return top + (height - top - bottom) * (high - v) / (high - low)

    step = next(s for s in (5, 10, 20, 25, 50, 100, 200, 500, 10**9) if (high - low) / s <= 6)
    grid = "".join(
        f'<line x1="{left}" x2="{width - right}" y1="{y(v):.1f}" y2="{y(v):.1f}" '
        f'stroke="var(--line)"/><text x="{left - 8}" y="{y(v) + 4:.1f}" text-anchor="end">{v:g}</text>'
        for v in range(math.ceil(low / step) * step, int(high) + 1, step)
    )
    months, seen = "", None
    for i, w in enumerate(weeks):
        if w["week"][:7] != seen and x(i) < width - right - 20:
            seen = w["week"][:7]
            month = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()[int(seen[5:]) - 1]
            months += f'<text x="{x(i):.1f}" y="{height - 10}" text-anchor="middle">{month}</text>'
    paths, ends = "", []
    for k, name in enumerate(["NIFTY 50", *names]):
        points = [(x(i), y(w[name]), w) for i, w in enumerate(weeks) if name in w]
        if not points:
            continue
        colour = f"var(--c{k})" if k else "var(--soft)"
        dash = "" if k else ' stroke-dasharray="6 4"'
        paths += (
            f'<polyline fill="none" stroke="{colour}" stroke-width="2"{dash} stroke-linejoin="round" '
            f'points="{" ".join(f"{px:.1f},{py:.1f}" for px, py, _ in points)}"/>'
        )
        paths += "".join(
            f'<circle cx="{px:.1f}" cy="{py:.1f}" r="7" fill="transparent">'
            f"<title>{escape(name)}, {w['week']}: {w[name]:g}</title></circle>"
            for px, py, w in points
        )
        ends.append([points[-1][1], name, points[-1][2][name], colour])
    ends.sort()
    for a, b in zip(ends, ends[1:]):  # push labels apart so none overlap
        b[0] = max(b[0], a[0] + 18)
    labels = "".join(
        f'<rect x="{width - right + 8}" y="{at - 5:.1f}" width="10" height="10" rx="2" fill="{colour}"/>'
        f'<text x="{width - right + 23}" y="{at + 4.5:.1f}" style="fill:var(--ink)">'
        f"{escape(name.title() if name == 'NIFTY 50' else name)} {value:.0f}</text>"
        for at, name, value, colour in ends
    )
    label = "Price over a year, starting at 100. Now: " + ", ".join(
        f"{n} {v:.0f}" for _, n, v, _ in ends
    )
    return (
        f'<div class="wrap"><svg viewBox="0 0 {width} {height}" style="width:100%;min-width:620px" '
        f'role="img" aria-label="{escape(label)}">{grid}{months}{paths}{labels}</svg></div>'
    )


def _ideas(research: dict | None) -> str:
    if not research or not research["stocks"]:
        return ""
    stocks = research["stocks"][:4]
    rows = ""
    for f in stocks:
        fu, an = f["fundamentals"], f["analysts"]
        fails = f.get("fails_health_checks") or []
        against = "; ".join((fails + f["red_flags"])[:2]) or "nothing flagged"
        against = against[0].upper() + against[1:]
        rows += (
            f"<tr><td><b>{escape(f['symbol'])}</b><div class='soft small'>{escape(f['sector'] or '')}"
            f"</div></td><td class='n'>{f['score']['total'] if f['score']['total'] is not None else '–'}</td>"
            f"<td class='n'>{fu['pe'] if fu['pe'] is not None else '–'}</td>"
            f"<td class='n {_tone(fu['profit_growth_yoy_pct'])}'>{_signed(fu['profit_growth_yoy_pct'], 0)}</td>"
            f"<td class='n'>{_signed(fu.get('profit_growth_3y_pct'), 0)}</td>"
            f"<td class='n'>{_signed(an['target_vs_price_pct'], 0)}</td><td>{escape(against)}</td></tr>"
        )
    return (
        '<h2>Shares you asked about</h2><p class="soft small">Price over the last year against the '
        "Nifty 50. Every line starts at 100.</p>"
        + _lines(research["charts"]["price_vs_nifty_1y"], [f["symbol"] for f in stocks])
        + '<div class="wrap"><table><tr><th>Share</th><th class="n">Score</th><th class="n">Price ÷ '
        'earnings</th><th class="n">Profit, last quarter</th><th class="n">Profit a year, 3 yrs</th>'
        f'<th class="n">Analyst target</th><th>Watch out for</th></tr>{rows}</table></div>'
        '<p class="soft small">The score sorts evidence. It does not predict returns.</p>'
    )


def _holdings(charts: dict) -> str:
    rows = "".join(
        f"<tr><td><b>{escape(h['symbol'])}</b></td><td class='soft'>{escape(h['sector'] or '–')}</td>"
        f"<td class='n'>{rupees(h['value'])}</td><td class='n'>{h['weight_pct']:.1f}%</td>"
        f"<td class='n {_tone(h['pnl'])}'>{_plus(h['pnl']) if h['pnl'] is not None else '–'}</td>"
        f"<td class='n {_tone(h['pnl_pct'])}'>{_signed(h['pnl_pct'], 0)}</td></tr>"
        for h in charts["holdings"]
    )
    return (
        '<h2>Everything you hold</h2><div class="wrap"><table><tr><th>Holding</th><th>Sector or type</th>'
        '<th class="n">Value</th><th class="n">Share</th><th class="n">Gain or loss</th><th class="n">'
        f"Change</th></tr>{rows}</table></div>"
    )


def render(charts: dict, *, as_of: str, plan: dict | None = None, research: dict | None = None,
           left_out: list[str] = ()) -> str:
    rows = charts["holdings"]
    top = charts["concentration"]
    brokers = " · ".join(
        f"{escape(b['label'].title())} {b['weight_pct']:.0f}%" for b in charts["by_broker"]
    )
    notes = [f"Prices as of {as_of}, India time."]
    if charts["unpriced"]:
        notes.append(f"No price found for: {', '.join(charts['unpriced'])}.")
    if left_out:
        notes.append(f"Left out at your request: {', '.join(left_out)}.")
    notes.append("Research to help you decide, not advice from a licensed adviser.")
    kinds = [(_KINDS.get(r["label"], r["label"]), r["weight_pct"]) for r in charts["by_asset_class"]]
    sizes = [(_SIZES.get(r["label"], r["label"]), r["weight_pct"]) for r in charts["by_market_cap"]]
    sectors = [(r["label"], r["weight_pct"]) for r in charts["by_sector"]]
    return (
        '<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" '
        'content="width=device-width,initial-scale=1"><title>PennyWise portfolio</title>'
        f"<style>{_CSS}</style><main><h1>Your portfolio</h1>"
        f'<div class="hero">{rupees(charts["total_value"])}</div>'
        f'<div><b class="{_tone(charts["total_pnl"])}">{_plus(charts["total_pnl"])} '
        f'({_signed(charts["total_pnl_pct"])})</b> <span class="soft">on '
        f'{rupees(charts["total_invested"])} invested</span></div>'
        '<div class="tiles">'
        f'<div class="tile"><span>Holdings</span><b>{len(rows)}</b></div>'
        f'<div class="tile"><span>Largest holding</span><b>'
        f'{escape(rows[0]["symbol"]) if rows else "–"} {top["largest_pct"]:.1f}%</b></div>'
        f'<div class="tile"><span>Top 10 together</span><b>{top["top_10_pct"]:.0f}%</b></div>'
        f'<div class="tile"><span>Where it is</span><b style="font-size:15px">{brokers or "–"}</b></div></div>'
        + _tracker(plan)
        + f'<h2>What it is made of</h2><div class="two">{_donut("What you own", kinds)}'
        f'{_donut("Size of companies", sizes)}</div>'
        + _gains(charts)
        + _bars("Sectors", "Share of your direct shares. Funds and gold are not included.", sectors)
        + _ideas(research)
        + _holdings(charts)
        + f'<footer>{" ".join(escape(n) for n in notes)}</footer></main></html>'
    )


def save(html: str) -> Path:
    """Write the page where only this user can read it."""
    from pennywise.credentials import write_private

    path = Path.home() / ".pennywise" / "dashboard.html"
    write_private(path, html)
    return path
