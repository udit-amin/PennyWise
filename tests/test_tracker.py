from datetime import date, datetime

import pytest

from pennywise import tagging, tracker, trades
from pennywise.cards import plan_card
from pennywise.connectors import groww_account as ga
from pennywise.connectors.broker import BrokerError

MON, TUE = date(2026, 12, 28), date(2026, 12, 29)


def step(side, symbol, quantity, **kw):
    return {"side": side, "symbol": symbol, "quantity": quantity, **kw}


def trade(side, symbol, quantity, price=100.0):
    return {"symbol": symbol, "isin": f"INE-{symbol}", "side": side, "quantity": quantity,
            "price": price}


def test_only_a_broker_trade_completes_a_step():
    tracker.save_plan([step("BUY", "AAA", 5)], TUE)
    assert tracker.report(TUE)["steps"][0]["status"] == "to do"
    tracker.record("groww", [trade("BUY", "AAA", 5)], TUE)
    report = tracker.report(TUE)
    assert report["steps"][0]["status"] == "done"
    assert "bought 5 AAA at ₹100.00" in plan_card(report)


def test_buying_more_than_the_first_step_starts_the_next():
    tracker.save_plan(
        [step("BUY", "AAA", 5), step("BUY", "AAA", 4, not_before="2027-01-28", condition="margin")],
        TUE,
    )
    tracker.record("groww", [trade("BUY", "AAA", 6)], TUE)
    first, second = tracker.report(TUE)["steps"]
    assert (first["status"], second["status"], second["left"]) == ("done", "part done", 3)
    assert second["timing"] == "waiting"
    assert tracker.report(TUE)["trades_outside_the_plan"] == []


def test_checking_twice_does_not_count_a_trade_twice():
    tracker.save_plan([step("BUY", "AAA", 10)], TUE)
    for quantity in (4, 6):  # the order filled further between checks
        tracker.record("groww", [trade("BUY", "AAA", quantity)], TUE)
    assert tracker.report(TUE)["steps"][0]["filled"] == 6


def test_trades_outside_the_plan_and_overdue_steps():
    tracker.save_plan([step("SELL", "OLD", 5, by="2026-12-28")], MON)
    tracker.record("kotak", [trade("BUY", "ZZZ", 3, 50)], TUE)
    report = tracker.report(TUE)
    assert report["steps"][0]["timing"] == "overdue"
    assert report["trades_outside_the_plan"] == [
        {"date": "2026-12-29", "symbol": "ZZZ", "side": "BUY", "quantity": 3, "price": 50}
    ]


def test_a_new_plan_keeps_what_was_done():
    tracker.save_plan([step("BUY", "AAA", 9), step("BUY", "BBB", 1)], MON)
    tracker.record("groww", [trade("BUY", "AAA", 6)], MON)
    tracker.save_plan([step("BUY", "CCC", 2)], TUE)
    assert [(s["symbol"], s["status"], s["quantity"]) for s in tracker.report(TUE)["steps"]] == [
        ("AAA", "done", 6), ("CCC", "to do", 2),
    ]


def test_skipping_a_step():
    tracker.save_plan([step("BUY", "AAA", 9)], TUE)
    tracker.set_status(1, "skipped", "results were weak")
    assert tracker.report(TUE)["steps"][0]["note"] == "results were weak"
    with pytest.raises(BrokerError, match="no step 7"):
        tracker.set_status(7, "skipped", None)


def test_unexplained_changes():
    def held(**q):
        return [{"symbol": s, "quantity": n} for s, n in q.items()]

    scope = ["groww"]
    assert tracker.compare_holdings(held(AAA=10), MON, scope) == []  # first look
    tracker.record("groww", [trade("BUY", "BBB", 6)], TUE)
    assert tracker.compare_holdings(held(AAA=10, BBB=6), TUE, scope) == []
    assert tracker.compare_holdings(held(AAA=20, BBB=6), TUE, scope) == [
        {"symbol": "AAA", "was": 10, "now": 20}
    ]
    # Leaving a holding out, or linking a broker, is not a sale.
    assert tracker.compare_holdings(held(BBB=6), TUE, ["groww", "AAA"]) == []


def test_reads_groww_delivery_trades_and_ignores_intraday(monkeypatch):
    row = {"trading_symbol": "AAA", "symbol_isin": "INE0", "segment": "CASH", "product": "CNC",
           "credit_quantity": 6, "buying_price": 3289.1, "debit_quantity": 0, "selling_price": 0.0,
           "last_traded_price": 3290.3}
    rows = [row, row | {"product": "MIS"}, row | {"segment": "FNO"}]
    account = ga.GrowwAccount.__new__(ga.GrowwAccount)
    monkeypatch.setattr(account, "_call", lambda tool, args: {"result": {"positions": rows}})
    assert account.todays_trades() == [
        {"symbol": "AAA", "isin": "INE0", "side": "BUY", "quantity": 6, "price": 3289.1, "ltp": 3290.3}
    ]


def test_shares_bought_today_join_the_portfolio(monkeypatch):
    class Broker:
        has_positions = True

        def __enter__(self):
            return self

        def __exit__(self, *a):
            pass

        def holdings_with_ltp(self):
            return [{"symbol": "INFY", "quantity": 4, "avg_price": 100, "ltp": 110, "ltp_source": "x"}]

        def todays_trades(self):
            return [trade("BUY", "INFY", 6, 110.0), trade("SELL", "TCS", 1)]

        def positions(self):
            return [{"symbol": "INFY", "quantity": 6, "product": "CNC"},
                    {"symbol": "NIFTYFUT", "quantity": 1, "product": "NRML"}]

    monkeypatch.setattr(tagging, "require_linked_brokers", lambda: ["groww"])
    monkeypatch.setattr(tagging, "open_broker", lambda name: Broker())
    snap = tagging.build_snapshot()
    (infy,) = snap.holdings
    assert (infy["quantity"], infy["avg_price"], infy["bought_today"]) == (10, 106, 6)
    assert [p["symbol"] for p in snap.positions] == ["NIFTYFUT"]
    assert len(tracker.logged_trades()) == 2


def test_logged_trades_extend_an_older_order_history():
    imported = [{**trade("BUY", "AAA", 1), "value": 100.0, "date": MON}]
    tracker.record("groww", [trade("BUY", "AAA", 2)], MON)
    assert len(trades.with_logged(imported)) == 1  # same day: already in the report
    tracker.record("groww", [trade("BUY", "AAA", 3)], TUE)
    assert [t["quantity"] for t in trades.with_logged(imported)] == [1, 3]


def test_market_hours():
    def at(day, hour, minute):
        return datetime(2026, 12, day, hour, minute, tzinfo=tracker.INDIA)

    assert tracker.market_open(at(29, 13, 0))
    assert not tracker.market_open(at(29, 8, 0)) and not tracker.market_open(at(27, 13, 0))
