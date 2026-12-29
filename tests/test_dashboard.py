import asyncio
import re
from html.parser import HTMLParser

from fastmcp import Client

from pennywise import dashboard, tagging, tracker
from pennywise.analytics.charts import chart_data
from pennywise.analytics.risk import analyze_portfolio
from pennywise.mcp.server import create_server

VOID = {"meta", "br", "line", "circle", "rect", "polyline"}


class Balanced(HTMLParser):
    """Fails on a tag closed in the wrong order."""

    def __init__(self):
        super().__init__()
        self.open = []

    def handle_starttag(self, tag, attrs):
        if tag not in VOID or tag == "circle":
            self.open.append(tag)

    def handle_startendtag(self, tag, attrs):
        pass

    def handle_endtag(self, tag):
        assert self.open and self.open[-1] == tag, (tag, self.open[-3:])
        self.open.pop()


def _page(holdings, **kw):
    page = dashboard.render(
        chart_data(holdings, analyze_portfolio(holdings)), as_of="29 December 2026, 13:00", **kw
    )
    parser = Balanced()
    parser.feed(page)
    assert parser.open == []
    assert "http" not in page  # nothing is loaded from, or sent to, the internet
    return page


def _row(symbol, ltp, avg=100, **kw):
    return {"symbol": symbol, "quantity": 1, "avg_price": avg, "ltp": ltp, **kw}


def test_page_shows_totals_and_escapes_names():
    page = _page([_row("UP", 150), _row("<script>x", 60)], left_out=["A & B Fund"])
    assert "₹210" in page and "+₹10" in page
    assert "<script" not in page and "&lt;script&gt;x" in page and "A &amp; B Fund" in page


def test_page_survives_an_empty_or_uncosted_portfolio():
    assert "₹0" in _page([])
    assert "NEW" in _page([_row("NEW", 10, None)])


def test_donut_has_at_most_four_slices():
    svg = dashboard._donut("T", [(str(i), 10) for i in range(8)])
    assert svg.count("<circle") == 4 and "Other <b>50%</b>" in svg


def test_trend_labels_never_overlap():
    weeks = [{"week": f"2026-{m:02d}-01", "NIFTY 50": 100, "A": 100, "B": 100.1, "C": 99.9}
             for m in range(1, 13)]
    svg = dashboard._lines(weeks, ["A", "B", "C"])
    at = sorted(float(y) for y in re.findall(r'y="([\d.]+)" style="fill:var\(--ink\)"', svg))
    assert len(at) == 4 and all(b - a >= 17.9 for a, b in zip(at, at[1:]))


def test_dashboard_tool_shows_todays_confirmed_trade(monkeypatch, tmp_path):
    class Broker:
        has_positions = False

        def __enter__(self):
            return self

        def __exit__(self, *a):
            pass

        def holdings_with_ltp(self):
            return [_row("INFY", 110, ltp_source="x")]

        def todays_trades(self):
            return [{"symbol": "TCS", "isin": "I", "side": "BUY", "quantity": 6, "price": 200.0}]

    opened = []
    monkeypatch.setattr("webbrowser.open", lambda link: opened.append(link) or True)
    monkeypatch.setattr(tagging, "require_linked_brokers", lambda: ["groww"])
    monkeypatch.setattr(tagging, "open_broker", lambda name: Broker())
    tracker.save_plan(
        [{"side": "BUY", "symbol": "TCS", "quantity": 9, "condition": "margin holds"}],
        tracker.india_now().date(),
    )

    async def go():
        async with Client(create_server()) as c:
            return (await c.call_tool_mcp("show_dashboard", {})).structuredContent

    result = asyncio.run(go())
    file = tmp_path / ".pennywise" / "dashboard.html"
    assert result["opened_on_computer"] and opened == [file.as_uri()]
    assert file.stat().st_mode & 0o077 == 0
    page = file.read_text()
    assert "Bought <b>6 TCS</b> at ₹200.00 on Groww" in page
    assert "6 of 9" in page and "margin holds" in page
