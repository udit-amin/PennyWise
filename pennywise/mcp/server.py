"""The PennyWise MCP server: portfolio tools plus one sub-server per broker.

    pennywise mcp                 # everything, over stdio
    pennywise mcp --only kotak    # a single broker's sub-server

Conversation, commentary and charts are the assistant's job; these tools return
data. The heavy imports stay inside the tools so the server starts quickly.
"""
from __future__ import annotations

from datetime import date
from typing import Annotated, Literal

from fastmcp import FastMCP
from fastmcp.exceptions import ToolError
from pydantic import BaseModel, Field

from pennywise.connectors.registry import BROKERS
from pennywise.mcp.broker_server import READ_ONLY, SESSION, broker_server

INSTRUCTIONS = """PennyWise reads the user's Indian brokerage accounts (Groww, Kotak Neo) and \
analyses the combined portfolio. It is read-only: it cannot place orders. Use it for any question \
about the user's own shares or investments, and start by calling the tool that answers it.

- Don't send the user to set up Groww's or Kotak's own MCP or connector; PennyWise connects to both.
- Not connected, or a login expired (Groww's does every day): call groww_connect or \
kotak_connect. It opens the sign-in page on their computer. Tell them what to do, then call the \
matching _status tool at once: it waits for them, so never ask them to say they're done. Then carry \
on with what they asked for.
- If the user can't sign in to Groww, read a holdings statement or screenshot they share and pass \
every holding to groww_import_holdings, copying numbers exactly.
- Never ask for passwords, PINs, OTPs or API keys.
- For stock ideas or "what should I buy": portfolio_charts, then find_stocks, then research_stocks \
on the best few. Never invent a candidate list.
- Draw charts from the rows these tools return, exactly as returned.
- When the user says they bought or sold something, call check_plan before replying. Only the broker \
confirms a trade. When they agree to a plan, call save_plan. In a new chat about their investments, \
check_plan shows what is due.
- Before suggesting any sale or swap, call tax_check with it. Never work out tax or holding \
periods yourself.
- If the user says a holding isn't theirs or to ignore it, call exclude_holdings. Don't recalculate \
without it yourself.
- Use only PennyWise's tools and what the user shares in the chat. Never browse their folders or \
ask for folder access.
- Draw real charts, never bars made of text characters. "card" is a short table of the key numbers: \
if your reply is passed on as text, for example from a project thread to its main chat, include it \
so the main chat can draw from it.
- Mention it when prices are delayed (ltp_source yfinance) or holdings are listed as unpriced.
- This is information, not investment advice.
"""


def _snapshot(refresh: bool):
    from pennywise.snapshot import Snapshot
    from pennywise.tagging import build_snapshot
    from pennywise.tracker import india_now, market_open

    # Prices and trades move while the market is open, so reuse it only briefly.
    max_age = 15 * 60 if market_open(india_now()) else 2 * 60 * 60
    snap = None if refresh else Snapshot.load_if_fresh(max_age_s=max_age)
    if snap is None:
        snap = build_snapshot()
        snap.save()
    return snap


def _risk(snap) -> dict:
    from pennywise.agents.risk_analyzer import risk_analyzer_node

    return risk_analyzer_node({
        "holdings": list(snap.holdings),
        "fundamentals": {
            h["symbol"]: {
                "broad_sector": h.get("broad_sector"),
                "sector": h.get("sector"),
                "industry": h.get("industry_raw") or h.get("industry"),
                "market_cap_cr": h.get("market_cap_cr"),
            }
            for h in snap.holdings if h.get("symbol")
        },
    })


def portfolio_snapshot(refresh: bool = False) -> dict:
    """List the user's shares across all connected brokers (Groww, Kotak Neo), one
    row per symbol, with sector, industry and market cap.

    Use when they ask what they own. If no account is connected, call
    groww_connect or kotak_connect.

    Served from a cache up to 15 minutes old in market hours and 2 hours otherwise.
    Includes shares bought today, marked bought_today. Set refresh=true to rebuild it, which
    takes about a second per holding. Imported Groww quantities only change when
    they are imported again.
    """
    snap = _snapshot(refresh)
    return {"fetched_at": snap.fetched_at, "holdings": snap.holdings, "positions": snap.positions}


def portfolio_risk(refresh: bool = False) -> dict:
    """How risky or well spread the user's portfolio is: concentration (HHI), sector
    and market-cap weights, largest holding, unrealised P&L and gaps.

    Use for "am I diversified?", "is this too risky?" and similar. If no account
    is connected, call groww_connect or kotak_connect."""
    snap = _snapshot(refresh)
    result = _risk(snap)
    return {"fetched_at": snap.fetched_at, "risk": result["risk_metrics"], "gaps": result["gaps"]}


def portfolio_charts(refresh: bool = False) -> dict:
    """How the user's portfolio is doing, as chart-ready rows: value, weight and P&L
    per holding, and allocation by sector, market cap, asset class and broker.

    Use for "how is my portfolio doing?" and for any portfolio chart. If no
    account is connected, call groww_connect or kotak_connect."""
    from pennywise.analytics.charts import chart_data
    from pennywise.cards import portfolio_card
    from pennywise.exclusions import excluded

    snap = _snapshot(refresh)
    result = _risk(snap)
    charts = chart_data(result["holdings"], result["risk_metrics"])
    left_out = excluded()
    card = portfolio_card(charts)
    if left_out:
        card += f"\n\nLeft out at your request: {', '.join(left_out)}"
    return {"fetched_at": snap.fetched_at, "card": card, "left_out": left_out, **charts}


def fundamentals(ticker: str) -> dict:
    """Fundamentals for one NSE ticker, from Screener.in."""
    from pennywise.connectors.screener import ScreenerScraper

    with ScreenerScraper() as s:
        return s.fetch(ticker).__dict__


Sector = Literal[
    "Financial Services", "Information Technology", "Consumer Goods", "Healthcare", "Energy",
    "Industrials", "Materials", "Communication Services", "Utilities", "Real Estate",
]
Size = Literal["large_cap", "mid_cap", "small_cap"]


def _holdings_for_research() -> tuple[list[dict], str]:
    """The portfolio if we can get it. Research is still useful without it."""
    from pennywise.connectors.broker import BrokerError
    from pennywise.connectors.registry import linked_brokers
    from pennywise.snapshot import Snapshot

    if snap := Snapshot.load_if_fresh():
        return snap.holdings, "included"
    if not linked_brokers():
        return [], "not included: no account is connected, so fit and overlap are unknown"
    try:
        return _snapshot(False).holdings, "included"
    except BrokerError as e:
        return [], f"not included: {e}"


def find_stocks(
    amount: Annotated[float | None, Field(gt=0, description="Rupees to invest")] = None,
    sector: Sector | None = None,
    size: Size | None = None,
    count: Annotated[int, Field(ge=1, le=10)] = 6,
) -> dict:
    """Shortlist Indian stocks the user doesn't own, screened from the whole Nifty 500.

    ALWAYS start here when the user asks what to buy, where to invest, or for stock
    ideas or recommendations. Never make up a list of candidates yourself. Companies
    with weak profits, high debt, shrinking earnings or poor analyst ratings are
    dropped before ranking; a price fall is never treated as a reason to buy.

    Leave sector and size empty for the best of the whole market. Set them only if
    the user asked, or to fill a gap in their portfolio. Takes about 20 seconds.
    Next, call research_stocks on the best few.
    """
    from pennywise import research

    holdings, portfolio = _holdings_for_research()
    found = research.find_stocks(holdings, amount=amount, sector=sector, size=size, count=count)
    return {"portfolio": portfolio, **found}


def research_stocks(
    symbols: Annotated[list[str], Field(min_length=1, max_length=6, description="NSE symbols")],
    amount: Annotated[float | None, Field(gt=0, description="Rupees to invest")] = None,
) -> dict:
    """Research up to 6 Indian stocks side by side: fundamentals, analyst ratings and
    targets, price trend, red flags, results date and fit with the user's portfolio,
    with chart-ready rows.

    Also use it to weigh a swap: include both the stock to sell and the ones to buy.
    Use for "is X a good stock?", "compare X and Y", future prospects, timing, or
    before giving any view on a stock. Check fails_health_checks and red_flags first.
    """
    from pennywise import research
    from pennywise.cards import comparison_card

    holdings, portfolio = _holdings_for_research()
    result = research.research_stocks(symbols, holdings, amount=amount)
    return {"portfolio": portfolio, "card": comparison_card(
        result["stocks"], amount, result["charts"]["price_vs_nifty_1y"]
    ), **result}


def review_holdings() -> dict:
    """Check every share the user owns, across all brokers, for signs the company has
    weakened. Use for "should I exit anything?", "what should I sell?", "which are my
    weakest holdings?" and before funding a new purchase by selling.

    Each gets a verdict: "holds up", "watch", "look closely" or "not enough data". A
    loss alone is never a reason. "Look closely" is a prompt to research, not to sell.
    """
    from pennywise import research
    from pennywise.cards import review_card

    result = research.review_holdings(_snapshot(False).holdings)
    return {"card": review_card(result), **result}


def exclude_holdings(
    names: Annotated[
        list[str], Field(min_length=1, description='Names or symbols; "gilt" matches every gilt fund')
    ],
    exclude: Annotated[bool, Field(description="False brings them back")] = True,
) -> dict:
    """Leave holdings out of the portfolio everywhere, or bring them back. Use when the
    user says something isn't theirs, belongs to a relative, or should be ignored.

    It is remembered in every chat until undone, and changes every total and percentage,
    so never exclude things by doing the sums yourself. Tell the user exactly which
    holdings were left out. Nothing changes in the brokerage account.
    """
    from pennywise import exclusions

    known = exclusions.excluded()
    if exclude:
        known = [h["symbol"] for h in _snapshot(False).holdings]
    found, unknown = exclusions.matching(names, known)
    if not found:
        raise ToolError(
            f"Nothing {'you hold' if exclude else 'currently left out'} matches: "
            f"{', '.join(names)}."
        )
    exclusions.change(found, exclude=exclude)
    return {
        "left_out_now" if exclude else "brought_back": found,
        "all_left_out": exclusions.excluded(),
        "not_found": unknown,
        "next_step": "Call portfolio_charts for the new totals.",
    }


def show_dashboard(
    symbols: Annotated[
        list[str] | None,
        Field(max_length=4, description="Shares being discussed, to add their price trend"),
    ] = None,
) -> dict:
    """Open a designed page of the user's whole portfolio in their computer's browser:
    totals, plan and trade tracking, what it is made of, gains and losses, sectors and
    every holding, plus price trends for any shares given.

    Use it whenever they ask to see their portfolio, a dashboard, an overview or their
    plan, and after a trade is confirmed. In the chat, add only a short answer and at most
    two simple charts; don't redraw what the page already shows.
    """
    from datetime import datetime

    from pennywise import dashboard, research, tracker
    from pennywise.analytics.charts import chart_data
    from pennywise.exclusions import excluded
    from pennywise.signin import open_page

    snap = _snapshot(False)
    result = _risk(snap)
    charts = chart_data(result["holdings"], result["risk_metrics"])
    found = research.research_stocks(symbols, snap.holdings) if symbols else None
    when = datetime.fromisoformat(snap.fetched_at.replace("Z", "+00:00")).astimezone(tracker.INDIA)
    page = dashboard.save(dashboard.render(
        charts,
        as_of=f"{when.day} {when:%B %Y, %H:%M}",
        plan=tracker.report(tracker.india_now().date()),
        research=found,
        left_out=excluded(),
    ))
    return {
        "opened_on_computer": open_page(page.as_uri()),
        "file": str(page),
        "total_value": charts["total_value"],
        "total_pnl": charts["total_pnl"],
        "total_pnl_pct": charts["total_pnl_pct"],
        "note": (
            "The page is on the computer running PennyWise, not on the web. If the user is on a "
            "phone, use portfolio_charts and draw the main charts in the chat instead."
        ),
    }


class PlanStep(BaseModel):
    side: Literal["BUY", "SELL"]
    symbol: str = Field(description="NSE symbol")
    quantity: float = Field(gt=0, allow_inf_nan=False)
    not_before: date | None = Field(default=None, description="Earliest date, if it should wait")
    by: date | None = Field(default=None, description="Deadline, if there is a real one")
    condition: str | None = Field(
        default=None, max_length=300, description="What must be true first, e.g. a results check"
    )
    reason: str | None = Field(default=None, max_length=300)


def save_plan(steps: Annotated[list[PlanStep], Field(min_length=1, max_length=20)]) -> dict:
    """Save what the user has decided to buy and sell, so progress can be tracked in any
    chat. Call it once they agree to a plan, including a single "buy 5 now, 4 later".

    Replaces the steps still to do; finished ones are kept. Saving places no orders.
    """
    from pennywise import tracker
    from pennywise.cards import plan_card

    today = tracker.india_now().date()
    tracker.save_plan([
        s.model_dump(mode="json") | {"symbol": s.symbol.strip().upper().removesuffix("-EQ")}
        for s in steps
    ], today)
    plan = tracker.report(today)
    return {"card": plan_card(plan), **plan, "next_step": "Call check_plan after they trade."}


def check_plan() -> dict:
    """Check the user's plan against what their brokers show right now: which orders went
    through, at what price, what is left, what is due, and any trade outside the plan.

    ALWAYS call this when the user says they bought or sold something, asks what's next,
    or returns to a plan. Never take a trade as done, or its quantity or price, from what
    they say alone. An order that isn't listed may still be open, rejected or cancelled.
    """
    from pennywise import tracker
    from pennywise.cards import plan_card
    from pennywise.connectors.broker import BrokerError
    from pennywise.connectors.registry import open_broker, require_linked_brokers
    from pennywise.credentials import mark_sources_changed
    from pennywise.exclusions import excluded

    today = tracker.india_now().date()
    before = {(t["symbol"], t["side"], t["quantity"]) for t in tracker.report(today)["trades_today"]}
    not_checked = {}
    linked = require_linked_brokers()
    for name in linked:
        try:
            with open_broker(name) as b:
                tracker.record(name, b.todays_trades(), today)
        except BrokerError as e:
            not_checked[name] = str(e)
    after = {(t["symbol"], t["side"], t["quantity"]) for t in tracker.report(today)["trades_today"]}
    if after != before:
        mark_sources_changed()  # so the portfolio is fetched again with the new trades
    changes = tracker.compare_holdings(_snapshot(False).holdings, today, linked + sorted(excluded()))
    plan = tracker.report(today)
    return {
        "card": plan_card(plan),
        **plan,
        "unexplained_changes": changes,
        **({"unexplained_note": (
            "These quantities changed without a trade PennyWise saw. It may be a trade on a day "
            "it wasn't checked, or a bonus, split or demerger. Ask the user."
        )} if changes else {}),
        "not_checked": not_checked,
    }


def update_plan_step(
    step: Annotated[int, Field(description="The step's id")],
    status: Literal["skipped", "planned"],
    note: Annotated[str | None, Field(max_length=300)] = None,
) -> dict:
    """Skip a step the user no longer wants, bring one back, or add a note, such as why a
    results check failed. Steps are only ever marked done by check_plan."""
    from pennywise import tracker
    from pennywise.cards import plan_card

    tracker.set_status(step, status, note)
    plan = tracker.report(tracker.india_now().date())
    return {"card": plan_card(plan), **plan}


def import_order_history(
    csv_text: Annotated[
        str | None,
        Field(description="The whole report as CSV, header row included, converted exactly from "
                          "the file the user attached to this chat."),
    ] = None,
    file_path: Annotated[
        str | None,
        Field(description="Only a path the user typed themselves, on the computer running "
                          "PennyWise. Never search their folders for one."),
    ] = None,
) -> dict:
    """Load the user's past trades from Groww's order history report, so gains can be
    split into short-term and long-term and tax estimated.

    Groww's login doesn't share past trades, so the user has to hand over the report.
    If they haven't, ask them to download it and attach it to the chat. Never look
    through their files for it. Each import replaces the one before; import again
    after they trade.
    """
    from pathlib import Path

    from pennywise import trades
    from pennywise.analytics.tax import match_trades

    if bool(csv_text) == bool(file_path):
        raise ToolError(f"Pass either csv_text or file_path. {trades.HOW_TO_GET}")
    if csv_text:
        found = trades.read_order_history_text(csv_text)
    else:
        found = trades.read_order_history_file(Path(file_path).expanduser())
    trades.save(found)
    days = [t["date"] for t in found]
    _, _, unmatched = match_trades(found)
    return {
        "trades": len(found), "first": min(days).isoformat(), "last": max(days).isoformat(),
        **({"warning": (
            f"{len(unmatched)} companies were sold with no purchase in this report, so it starts "
            "too late. Ask for one from before the first purchase; tax_check works meanwhile "
            "but its yearly totals are incomplete."
        )} if unmatched else {}),
        "next_step": "Compare the number of trades with the report, then call tax_check.",
    }


class Sale(BaseModel):
    symbol: str
    quantity: float = Field(gt=0, allow_inf_nan=False)


def tax_check(
    selling: Annotated[
        list[Sale] | None, Field(description="What they are thinking of selling, if anything")
    ] = None,
) -> dict:
    """Short-term and long-term gains on each holding, the tax if sold now, and when
    waiting would cut it. Also shows the tax-free long-term allowance left this year.

    ALWAYS call this before suggesting that the user sell, trim or swap anything, with
    the sale in ``selling``. Never work out holding periods or tax yourself. If it says
    there are no trades, call import_order_history.
    """
    from datetime import datetime, timedelta, timezone

    from pennywise import trades
    from pennywise.analytics.tax import tax_report
    from pennywise.cards import tax_card

    history = trades.with_logged(trades.load())
    if not history:
        raise ToolError(
            "No trade history yet. Ask the user to download their order history and attach it "
            "to this chat, then call import_order_history. " + trades.HOW_TO_GET
        )
    snap = _snapshot(False)
    india = datetime.now(timezone(timedelta(hours=5.5))).date()
    wanted: dict[str, float] = {}
    for s in selling or []:
        symbol = s.symbol.strip().upper().removesuffix("-EQ")
        wanted[symbol] = wanted.get(symbol, 0) + s.quantity
    report = tax_report(history, snap.holdings, india, wanted or None)
    return {
        "card": tax_card(report),
        "trades_up_to": max(t["date"] for t in history).isoformat(),
        **report,
    }


def portfolio_review() -> str:
    """A plain-language check-up of the whole portfolio, with charts."""
    return (
        "Review my portfolio using PennyWise. Connect my broker first if needed. Start with the "
        "one or two things that matter most, show my allocation by sector and my biggest holdings "
        "as charts, and explain any term I might not know."
    )


def am_i_diversified() -> str:
    """Whether too much money is in one company or sector."""
    return (
        "Using PennyWise, check whether too much of my money is in one company, sector or company "
        "size. Show a chart and tell me what the numbers mean in everyday language."
    )


def where_to_invest(amount: str) -> str:
    """Research stock ideas for an amount in rupees, with charts."""
    return (
        f"I have {amount} rupees to invest in shares. Using PennyWise, show where my portfolio "
        "stands today, screen the market, research the best few and compare them with charts. "
        "Include the risks, what analysts say, how each would change my portfolio, and timing."
    )


def connect_my_broker() -> str:
    """Sign in to Groww or Kotak Neo."""
    return (
        "Help me connect my brokerage account to PennyWise. Ask whether I use Groww, Kotak Neo or "
        "both, then take me through signing in one step at a time."
    )


def create_server(only: str | None = None) -> FastMCP:
    """The full server, or with ``only`` a server for that one broker."""
    if only:
        return broker_server(only)

    server = FastMCP("PennyWise", instructions=INSTRUCTIONS)
    tools = [
        portfolio_snapshot, portfolio_risk, portfolio_charts,
        find_stocks, research_stocks, review_holdings, fundamentals, tax_check, check_plan, show_dashboard,
    ]
    for fn in tools:
        server.tool(fn, annotations={"title": fn.__name__.replace("_", " ").title(), **READ_ONLY})
    server.tool(save_plan, annotations={"title": "Save plan", **SESSION})
    server.tool(update_plan_step, annotations={"title": "Update plan step", **SESSION})
    server.tool(exclude_holdings, annotations={"title": "Leave out holdings", **SESSION})
    server.tool(
        import_order_history, annotations={"title": "Import order history", **SESSION}
    )
    for fn in (portfolio_review, am_i_diversified, where_to_invest, connect_my_broker):
        server.prompt(fn)
    for name in BROKERS:
        server.mount(broker_server(name), namespace=name)
    return server


if __name__ == "__main__":
    create_server().run(show_banner=False)
