"""End-to-end tagged-holdings builder used by the snapshot command.

Combines every linked broker (holdings + LTP) and ScreenerScraper (sector /
industry / market cap), normalising every row into the dict shape the rest
of the codebase consumes:

    {
      "symbol", "quantity", "avg_price", "ltp", "brokers",
      "broad_sector", "sector", "industry", "industry_raw",
      "market_cap_cr",
    }
"""
from __future__ import annotations

from dataclasses import asdict

from pennywise import tracker
from pennywise.analytics.merge import merge_holdings
from pennywise.analytics.sectors import canonicalize_sector
from pennywise.connectors.broker import BrokerError
from pennywise.connectors.registry import open_broker, require_linked_brokers
from pennywise.connectors.screener import ScreenerScraper
from pennywise.exclusions import keep
from pennywise.listings import apply_listing, nse500
from pennywise.snapshot import Snapshot, stamp_now


def _tag_one(holding: dict, screener: ScreenerScraper) -> dict:
    sym = holding.get("symbol")
    # Screener only covers companies, and funds have no sector of their own.
    if not sym or holding.get("asset_class") in ("mutual_fund", "etf", "gold_silver"):
        return holding
    # NSE's list already gives sector and size. A Screener page for each of these
    # would make the first load several times slower for nothing the charts use.
    if sym in nse500():
        return apply_listing(holding)
    try:
        f = asdict(screener.fetch(sym))
    except Exception as e:
        f = {"error": str(e)}
    industry_for_canon = f.get("broad_sector") or f.get("sector") or f.get("industry")
    holding["broad_sector"] = f.get("broad_sector")
    holding["sector"] = canonicalize_sector(industry_for_canon) if industry_for_canon else canonicalize_sector(sym)
    holding["industry_raw"] = f.get("industry")
    holding["industry"] = f.get("industry")
    holding["market_cap_cr"] = f.get("market_cap_cr")
    holding["fundamentals_error"] = f.get("error")
    return apply_listing(holding)


def _bought_today(broker, name: str) -> list[dict]:
    """Shares bought today, which the broker lists as holdings only after settlement.

    Also writes today's trades down for the tracker. Sales aren't subtracted: brokers
    differ on whether holdings already reflect them.
    """
    try:
        trades = broker.todays_trades()
    except BrokerError:
        return []  # the plan check reports this; the portfolio is still useful
    tracker.record(name, trades, tracker.india_now().date())
    return [
        {"symbol": t["symbol"], "isin": t.get("isin"), "quantity": t["quantity"],
         "avg_price": t["price"], "ltp": t.get("ltp") or t["price"], "ltp_source": name,
         "bought_today": t["quantity"]}
        for t in trades if t["side"] == "BUY"
    ]


def build_snapshot(*, progress: callable | None = None) -> Snapshot:
    """Fetch live holdings, attach LTP, tag with sector / industry / mcap.

    ``progress`` is called with (idx, total, symbol) after each Screener fetch
    so the CLI can render a progress bar without coupling this module to rich.
    """
    by_broker: dict[str, list[dict]] = {}
    positions: list[dict] = []
    # A broker that fails aborts the snapshot: silently leaving one account out
    # would make every weight and risk number wrong.
    for name in require_linked_brokers():
        with open_broker(name) as b:
            by_broker[name] = b.holdings_with_ltp()
            by_broker[name] += _bought_today(b, name)
            if b.has_positions:
                # Delivery trades are counted above; only true positions stay here.
                positions += [
                    {**p, "broker": name} for p in b.positions()
                    if p.get("product") not in ("CNC", "MTF")
                ]
    holdings = keep(merge_holdings(by_broker))
    positions = keep(positions)

    with ScreenerScraper() as scr:
        total = len(holdings)
        for i, h in enumerate(holdings, 1):
            _tag_one(h, scr)
            if progress:
                progress(i, total, h.get("symbol"))

    return Snapshot(fetched_at=stamp_now(), holdings=holdings, positions=positions)
