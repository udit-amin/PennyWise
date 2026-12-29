import pytest

from pennywise import tagging
from pennywise.analytics.charts import chart_data
from pennywise.analytics.risk import analyze_portfolio
from pennywise.connectors.broker import BrokerError
from pennywise.tagging import merge_holdings


def _row(sym, qty, avg, ltp=100.0):
    return {"symbol": sym, "quantity": qty, "avg_price": avg, "ltp": ltp, "ltp_source": "x"}


def test_merge_adds_quantities_and_weights_cost():
    rows = merge_holdings({
        "groww": [_row("INFY", 10, 100), _row("TCS", 1, 50)],
        "kotak": [_row("INFY", 30, 200)],
    })
    infy = next(r for r in rows if r["symbol"] == "INFY")
    assert len(rows) == 2
    assert (infy["quantity"], infy["avg_price"]) == (40, 175)
    assert infy["brokers"] == {"groww": 10, "kotak": 30}


def test_merge_does_not_invent_a_cost():
    rows = merge_holdings({"a": [_row("INFY", 10, 100)], "b": [_row("INFY", 10, None)]})
    assert rows[0]["avg_price"] is None


def test_unpriced_and_uncosted_holdings_are_reported_not_miscounted():
    risk = analyze_portfolio([
        _row("INFY", 1, 50), _row("TCS", 1, None), _row("GHOST", 5, 10, ltp=None),
    ])
    assert risk["unpriced"] == ["GHOST"]
    assert risk["total_value"] == 200
    assert risk["unrealised_pnl_pct"] == pytest.approx(1.0)


def test_chart_rows():
    holdings = merge_holdings({"groww": [_row("INFY", 1, 50)], "kotak": [_row("TCS", 3, None)]})
    data = chart_data(holdings, analyze_portfolio(holdings))
    assert [h["symbol"] for h in data["holdings"]] == ["TCS", "INFY"]
    assert data["holdings"][1]["pnl_pct"] == 100
    assert data["holdings"][0]["pnl"] is None
    assert data["by_broker"][0] == {"label": "kotak", "value": 300, "weight_pct": 75}


def test_snapshot_fails_rather_than_dropping_a_broker(monkeypatch):
    def broken(name):
        raise BrokerError("down")

    monkeypatch.setattr(tagging, "require_linked_brokers", lambda: ["groww"])
    monkeypatch.setattr(tagging, "open_broker", broken)
    with pytest.raises(BrokerError):
        tagging.build_snapshot()


def test_funds_are_labelled_instead_of_unknown():
    holdings = [_row("MOSMALL250", 1, 50), _row("GOLDBEES", 1, 50)]
    rows = chart_data(holdings, analyze_portfolio(holdings))["holdings"]
    assert {r["symbol"]: r["sector"] for r in rows} == {
        "MOSMALL250": "Index fund / ETF", "GOLDBEES": "Gold / silver",
    }


def test_only_companies_outside_the_nse_list_are_looked_up(monkeypatch):
    looked_up = []

    class Broker:
        has_positions = False

        def __enter__(self):
            return self

        def __exit__(self, *a):
            pass

        def todays_trades(self):
            return []

        def holdings_with_ltp(self):
            fund = _row("SOME FUND", 1, 50) | {"asset_class": "mutual_fund"}
            return [_row("INFY", 1, 50), _row("TINYCO", 1, 50), fund]

    class Screener:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            pass

        def fetch(self, symbol):
            looked_up.append(symbol)
            raise ValueError

    monkeypatch.setattr(tagging, "require_linked_brokers", lambda: ["groww"])
    monkeypatch.setattr(tagging, "open_broker", lambda name: Broker())
    monkeypatch.setattr(tagging, "ScreenerScraper", Screener)
    snap = tagging.build_snapshot()
    assert looked_up == ["TINYCO"]
    assert snap.holdings[0]["sector"] == "Information Technology"
