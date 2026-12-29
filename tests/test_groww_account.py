"""Groww browser sign-in and reads, with Groww's servers faked."""
import time
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest

from pennywise import credentials
from pennywise.connectors import groww_account as ga
from pennywise.connectors.broker import BrokerError, BrokerLoginRequired
from pennywise.connectors.groww_import import GrowwImport, ImportedHolding
from pennywise.connectors.hosted import HostedAuthError
from pennywise.connectors.registry import linked_source, open_broker


@pytest.fixture
def groww(monkeypatch):
    server = {"redirect_uris": [ga.REDIRECT_URI], "token": {"access_token": "tok"}, "forms": []}

    def post(url, **kw):
        if url == ga.REGISTER_URL:
            return {"client_id": "cid", "client_secret": "cs", "redirect_uris": server["redirect_uris"]}
        server["forms"].append(kw["data"])
        return server["token"]

    monkeypatch.setattr(ga, "_post", post)
    monkeypatch.setattr(ga, "_listen", lambda: None)
    monkeypatch.setattr(ga, "_pending", None)
    return server


def _state(link):
    return parse_qs(urlsplit(link).query)["state"][0]


def _signed_in(expires_in=3600):
    credentials.set_account_session(
        "groww", {"access_token": "tok", "expires_at": time.time() + expires_in}
    )


def test_sign_in_checks_state_once(groww):
    state = _state(ga.start())
    assert not ga.complete({"state": "forged", "code": "c"})
    assert not ga.GrowwAccount.is_linked()
    assert ga.complete({"state": state, "code": "c"})
    assert linked_source("groww") is ga.GrowwAccount
    assert not ga.complete({"state": state, "code": "c"})
    assert len(groww["forms"]) == 1 and groww["forms"][0]["code_verifier"]


def test_stops_before_the_browser_if_groww_drops_our_address(groww):
    groww["redirect_uris"] = ["https://claude.ai/api/mcp/auth_callback"]
    with pytest.raises(BrokerError, match="no longer accepts"):
        ga.start()


def test_failed_exchange_is_reported(groww):
    groww["token"] = {}
    assert not ga.complete({"state": _state(ga.start()), "code": "c"})
    assert "no access token" in credentials.get_account_session("groww")["error"]
    assert not ga.GrowwAccount.is_linked()


def test_browser_callback_listener(groww, monkeypatch):
    monkeypatch.undo()
    monkeypatch.setenv("HOME", str(credentials.credentials_path().parent.parent))
    monkeypatch.setattr(ga, "PORT", 52199)
    monkeypatch.setattr(ga, "_post", lambda url, **kw: (
        {"client_id": "c", "redirect_uris": [ga.REDIRECT_URI]}
        if url == ga.REGISTER_URL else {"access_token": "tok"}))
    monkeypatch.setattr(ga.creds_mod, "set_account_session", lambda *a: None)
    monkeypatch.setattr(ga.creds_mod, "mark_sources_changed", lambda: None)
    state = _state(ga.start())
    r = httpx.get(f"http://127.0.0.1:52199/oauth/callback?state={state}&code=c", timeout=5)
    assert r.status_code == 200 and "connected" in r.text


def test_reads_only_the_two_portfolio_tools(monkeypatch):
    _signed_in()
    calls = []

    def call(url, tool, args, *, label, token):
        calls.append((tool, token))
        # The shape Groww's server returned in December 2026.
        row = {"trading_symbol": "INFY", "quantity": 2.0, "average_price": 1400.0,
               "invested_value": "2.80 thousands", "symbol_isin": "INE009A01021"}
        return {"result_timestamp": "x", "result": {"holdings": [row], "positions": [row]}}

    monkeypatch.setattr(ga, "call_tool", call)
    with open_broker("groww") as b:
        assert b.holdings()[0]["avg_price"] == 1400
        b.positions()
    assert calls == [
        ("get_equity_portfolio_holdings", "tok"), ("get_my_trading_positions_today", "tok"),
    ]


def test_prices_accept_only_exact_nse_symbols(monkeypatch):
    _signed_in()
    quotes = {
        "NSE-Infosys": {"symbol": "INFY", "ltp": 1093.3},
        "BSE-Infosys": {"symbol": "500209", "ltp": 1091.95},
        "NSE-Ramky Infrastructure": {"symbol": "RAMKY", "ltp": 344.15},
        "NSE-Halted": {"symbol": "HALTED", "ltp": 0},
    }
    monkeypatch.setattr(ga, "call_tool", lambda *a, **k: {"result": {"ltp_results": quotes}})
    assert open_broker("groww").ltp(["INFY", "HALTED", "MISSING"]) == {"INFY": 1093.3}


def test_refused_login_asks_to_sign_in_again(monkeypatch):
    _signed_in()

    def refuse(*a, **k):
        raise HostedAuthError

    monkeypatch.setattr(ga, "call_tool", refuse)
    with pytest.raises(BrokerLoginRequired, match="expired.*connect"):
        open_broker("groww").holdings()
    assert linked_source("groww") is None


def test_falls_back_to_an_import_when_the_login_expires():
    GrowwImport.save([ImportedHolding(symbol="INFY", quantity=1)])
    _signed_in()
    assert linked_source("groww") is ga.GrowwAccount
    _signed_in(expires_in=-1)
    assert linked_source("groww") is GrowwImport
