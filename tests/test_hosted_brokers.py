"""Linking and reading Kotak Neo (sign-in) and Groww (import), network faked."""
import time
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import httpx
import pytest
from pydantic import ValidationError

from pennywise.connectors import hosted, kotak
from pennywise.connectors.broker import BrokerError, BrokerLoginRequired
from pennywise.connectors.groww_import import GrowwImport, ImportedHolding
from pennywise.connectors.hosted import normalise
from pennywise.connectors.kotak import KotakConnector
from pennywise.connectors.registry import linked_brokers, open_broker
from pennywise.snapshot import Snapshot

# ── normalise ─────────────────────────────────────────────────────────


@pytest.mark.parametrize("payload", [
    [{"tradingSymbol": "INFY-EQ", "quantity": "10", "averagePrice": "1400"}],
    {"data": [{"symbol": "infy", "qty": 10, "avg_price": 1400}]},
    {"result": '{"holdings": [{"trdSym": "INFY-EQ", "quantity": 10, "averagePrice": 1400}]}'},
])
def test_normalise_accepts_known_shapes(payload):
    row = normalise(payload, label="X", what="holdings")[0]
    assert (row["symbol"], row["quantity"], row["avg_price"]) == ("INFY", 10.0, 1400.0)


def test_normalise_refuses_to_guess_and_never_leaks_values():
    with pytest.raises(BrokerError) as e:
        normalise([{"mystery": "SECRET-VALUE", "quantity": 1}], label="X", what="holdings")
    assert "mystery" in str(e.value) and "SECRET-VALUE" not in str(e.value)
    with pytest.raises(BrokerError):
        normalise("some prose", label="X", what="holdings")


# ── Kotak ─────────────────────────────────────────────────────────────


HEADER = (
    "Average Purchase Price,Shares Owned,Market Segment,Total Cost of Holdings,Market Value,"
    "Instrument Type,Current Price,Stock Ticker,Stock Name,Industry Sector,"
    "Available Quantity for Sell,Security Type,Security Subtype\r\n"
)
SHARE = "9.57,35,nse_cm,334.95,350,Equity,10,IDEA,VODAFONE IDEA LTD,Telecom,35,EQUITY STOCK,X\r\n"
GOLD = "50,10,nse_cm,500,600,Equity,60,ABCG,ABC GOLD ETF,Finance,10,ETF,ETF\r\n"
FUND = "100.5,20.25,,2035,2430,Mutual Fund,120,-,ABC FLEXI CAP FUND,Fund,20,,\r\n"


@pytest.fixture
def kotak_server(monkeypatch):
    """Replies in the forms Kotak really sent in December 2026."""
    server = SimpleNamespace(scanned=False, expired=False, confirmed=False, calls=[])
    server.holdings = HEADER + SHARE + GOLD + FUND

    def call(url, tool, args, *, label, token=None):
        server.calls.append(tool)
        if tool == "get_login":
            return {
                "HyperLink": "[Click here to Login to Kotak App](https://neo.kotaksecurities.com/l?x=1)",
                "sessionid": "abc12345", "important": "sessionid is sensitive",
            }
        if tool == "validate_login":
            if server.scanned and not server.confirmed:
                server.confirmed = True
                return {"message": "Success"}
            return {"message": "Neo user login session failed with status 400", "status_code": 400}
        if server.expired or not server.scanned:
            return "Session authentication failed. Please login again."
        if tool == "get_positions":
            return [{"stCode": 5203, "errMsg": "No Data", "desc": "data not found", "stat": "Not_Ok"}]
        return server.holdings

    monkeypatch.setattr(kotak, "call_tool", call)
    return server


def _connect(server):
    KotakConnector.connect("abcde")
    server.scanned = True
    assert KotakConnector.finish_connect()


def test_kotak_sign_in_keeps_session_id_out_of_the_chat(kotak_server):
    started = KotakConnector.connect("abcde")
    assert started["link"] == "https://neo.kotaksecurities.com/l?x=1"
    assert "abc12345" not in str(started)
    assert not KotakConnector.finish_connect()  # not scanned yet
    kotak_server.scanned = True
    assert KotakConnector.finish_connect()
    assert linked_brokers() == ["kotak"]


def test_kotak_connects_even_if_the_one_confirmation_was_missed(kotak_server):
    KotakConnector.connect("ABCDE")
    kotak_server.scanned = kotak_server.confirmed = True
    assert KotakConnector.finish_connect()


def test_kotak_shares_etfs_and_mutual_funds(kotak_server):
    _connect(kotak_server)
    with open_broker("kotak") as b:
        share, gold, fund = b.holdings_with_ltp()
        assert b.positions() == []
    assert (share["symbol"], share["quantity"], share["avg_price"]) == ("IDEA", 35, 9.57)
    assert (share["ltp"], share["ltp_source"]) == (10, "kotak")
    assert gold["asset_class"] == "gold_silver"
    assert (fund["symbol"], fund["asset_class"]) == ("ABC FLEXI CAP FUND", "mutual_fund")
    assert fund["ltp"] == 120


def test_mutual_funds_count_in_the_total_but_not_as_stocks(kotak_server):
    from pennywise.analytics.charts import chart_data
    from pennywise.analytics.merge import merge_holdings
    from pennywise.analytics.risk import analyze_portfolio

    _connect(kotak_server)
    holdings = merge_holdings({"kotak": open_broker("kotak").holdings_with_ltp()})
    risk = analyze_portfolio(holdings)
    assert risk["total_value"] == 350 + 600 + 2430 and risk["stock_value"] == 350
    labels = {r["symbol"]: r["sector"] for r in chart_data(holdings, risk)["holdings"]}
    assert labels["ABC FLEXI CAP FUND"] == "Mutual fund" and labels["ABCG"] == "Gold / silver"


def test_kotak_expiry_asks_to_sign_in_and_remembers_client_code(kotak_server):
    _connect(kotak_server)
    kotak_server.expired = True
    with pytest.raises(BrokerLoginRequired, match="expired.*connect"):
        KotakConnector().holdings()
    assert linked_brokers() == []
    assert KotakConnector.connect()["link"]  # no client code needed this time


def test_kotak_empty_and_unknown_replies(kotak_server):
    _connect(kotak_server)
    kotak_server.holdings = "No holdings found"
    assert KotakConnector().holdings() == []
    kotak_server.holdings = "Something,New\r\n1,2"
    with pytest.raises(BrokerError, match="format"):
        KotakConnector().holdings()


def test_kotak_needs_a_valid_client_code(kotak_server):
    with pytest.raises(BrokerError, match="client code"):
        KotakConnector.connect()
    assert kotak_server.calls == []


# ── Groww import ──────────────────────────────────────────────────────


def _import(*rows):
    GrowwImport.save([ImportedHolding(**r) for r in rows])


def test_groww_import_replaces_the_previous_one_and_uses_groww_prices():
    _import({"symbol": "OLD", "quantity": 1})
    _import({"symbol": "infy-eq", "quantity": 10, "avg_price": 1400, "ltp": 1500})
    with open_broker("groww") as b:
        rows = b.holdings_with_ltp()
    assert rows == [{
        "symbol": "INFY", "quantity": 10, "avg_price": 1400, "ltp": 1500, "ltp_source": "groww",
    }]


@pytest.mark.parametrize("bad", [
    {"symbol": "../etc", "quantity": 1},
    {"symbol": "INFY", "quantity": 0},
    {"symbol": "INFY", "quantity": float("nan")},
    {"symbol": "INFY", "quantity": 1, "avg_price": -5},
])
def test_groww_import_rejects_bad_rows(bad):
    with pytest.raises(ValidationError):
        ImportedHolding(**bad)


def test_old_groww_import_is_not_used(monkeypatch):
    _import({"symbol": "INFY", "quantity": 1})
    assert linked_brokers() == ["groww"]
    now = time.time()
    monkeypatch.setattr(time, "time", lambda: now + 13 * 3600)
    assert linked_brokers() == []
    with pytest.raises(BrokerLoginRequired, match="import_holdings"):
        open_broker("groww")


def test_missing_prices_fall_back_to_yfinance(monkeypatch):
    monkeypatch.setattr(
        "pennywise.connectors.yfinance_client.YFinanceClient.last_prices",
        lambda self, tickers: {t: 99.0 for t in tickers},
    )
    _import({"symbol": "INFY", "quantity": 1, "ltp": 1500}, {"symbol": "TCS", "quantity": 1})
    with open_broker("groww") as b:
        prices = {r["symbol"]: (r["ltp"], r["ltp_source"]) for r in b.holdings_with_ltp()}
    assert prices == {"INFY": (1500, "groww"), "TCS": (99.0, "yfinance")}


def test_importing_outdates_the_cached_snapshot():
    old = datetime.now(timezone.utc) - timedelta(minutes=5)
    Snapshot(fetched_at=old.isoformat(), holdings=[]).save()
    assert Snapshot.load_if_fresh() is not None
    _import({"symbol": "INFY", "quantity": 1})
    assert Snapshot.load_if_fresh() is None


def test_status_codes_found_inside_exception_groups():
    req = httpx.Request("GET", "https://x")
    inner = httpx.HTTPStatusError("no", request=req, response=httpx.Response(401, request=req))
    assert hosted._status_codes(ExceptionGroup("g", [RuntimeError(), inner])) == {401}
