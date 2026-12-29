"""Sign in to Groww with the user's normal login, on their own computer.

Groww's MCP server only sends logins back to a fixed set of addresses. One of
them, ``localhost:52155``, is the setup Groww publishes for apps that run on a
computer (tech.groww.in, "Building Groww MCP"), so that is the one we use. It
can't work for a hosted server or a phone.

Groww's login also permits placing orders and can't be limited to reading. The
token therefore stays in PennyWise's private file and is only used to read.
"""
from __future__ import annotations

import base64
import hashlib
import secrets
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from typing import Any
from urllib.parse import parse_qs, urlencode, urlsplit

import httpx

from pennywise import credentials as creds_mod
from pennywise.connectors.broker import Broker, BrokerError, login_required, to_float
from pennywise.connectors.hosted import HostedAuthError, call_tool, normalise

MCP_URL = "https://mcp.groww.in/mcp/"
AUTHORIZE_URL = "https://groww.in/oauth/authorize"
TOKEN_URL = "https://api.groww.in/oauth2/v1/token"
REGISTER_URL = "https://api.groww.in/oauth2/v1/register"
PORT = 52155
CALLBACK_PATH = "/oauth/callback"
REDIRECT_URI = f"http://localhost:{PORT}{CALLBACK_PATH}"
PENDING_TTL_S = 600
# Logins end at 6 AM India time; this is only used when a response doesn't say.
DEFAULT_TOKEN_TTL_S = 24 * 60 * 60

_lock = threading.Lock()
_pending: dict | None = None
_listener: HTTPServer | None = None


def _post(url: str, **kwargs: Any) -> dict:
    try:
        r = httpx.post(url, timeout=20, headers={"Accept": "application/json"}, **kwargs)
    except httpx.HTTPError as e:
        raise BrokerError(f"Groww sign-in failed ({type(e).__name__}).") from e
    try:
        data = r.json()
    except ValueError:
        data = None
    if r.is_error or not isinstance(data, dict):
        raise BrokerError(f"Groww sign-in failed: HTTP {r.status_code}.")
    return data


def start() -> str:
    """Begin a sign-in and return the link for the user to open."""
    global _pending
    client = _post(REGISTER_URL, json={
        "client_name": "PennyWise",
        "redirect_uris": [REDIRECT_URI],
        "grant_types": ["authorization_code"],
        "response_types": ["code"],
        "token_endpoint_auth_method": "client_secret_basic",
    })
    # Groww answers with its own list instead of ours. Checking it here avoids
    # sending the user to approve a login that can't come back.
    if REDIRECT_URI not in (client.get("redirect_uris") or []) or not client.get("client_id"):
        raise BrokerError("Groww no longer accepts sign-ins from apps on a computer.")
    verifier = secrets.token_urlsafe(64)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest())
    state = secrets.token_urlsafe(32)
    with _lock:
        _listen()
        _pending = {
            "state": state,
            "verifier": verifier,
            "client_id": client["client_id"],
            "client_secret": client.get("client_secret") or "",
            "deadline": time.time() + PENDING_TTL_S,
        }
    return f"{AUTHORIZE_URL}?" + urlencode({
        "response_type": "code",
        "client_id": client["client_id"],
        "redirect_uri": REDIRECT_URI,
        "state": state,
        "code_challenge": challenge.rstrip(b"=").decode(),
        "code_challenge_method": "S256",
    })


def is_pending() -> bool:
    """True while a sign-in started here is waiting for the user."""
    pending = _pending
    return bool(pending) and time.time() < pending["deadline"]


def complete(params: dict[str, str]) -> bool:
    """Handle the browser's return. True when the user is now signed in."""
    global _pending
    with _lock:
        pending = _pending
        if (
            not pending
            or time.time() > pending["deadline"]
            or not secrets.compare_digest(
                params.get("state", "").encode(), pending["state"].encode()
            )
        ):
            return False
        _pending = None  # single use, whatever happens next
    if not params.get("code"):
        return False
    try:
        token = _post(
            TOKEN_URL,
            data={
                "grant_type": "authorization_code",
                "code": params["code"],
                "redirect_uri": REDIRECT_URI,
                "client_id": pending["client_id"],
                "code_verifier": pending["verifier"],
            },
            auth=(pending["client_id"], pending["client_secret"]),
        )
        access_token = token.get("access_token")
        if not access_token:
            raise BrokerError("Groww returned no access token.")
    except BrokerError as e:
        creds_mod.set_account_session("groww", {"error": str(e)})
        return False
    ttl = float(token.get("expires_in") or DEFAULT_TOKEN_TTL_S)
    creds_mod.set_account_session(
        "groww", {"access_token": access_token, "expires_at": time.time() + ttl}
    )
    creds_mod.mark_sources_changed()
    return True


def _listen() -> None:
    """Answer on the localhost address until this sign-in finishes or lapses."""
    global _listener
    if _listener:
        return

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            parts = urlsplit(self.path)
            if parts.path != CALLBACK_PATH:
                self.send_error(404)
                return
            ok = complete({k: v[0] for k, v in parse_qs(parts.query).items()})
            message = (
                "Groww is connected. You can close this tab and return to your chat."
                if ok
                else "Groww sign-in didn't complete. Return to your chat and start again."
            )
            body = (
                f"<!doctype html><meta charset=utf-8><title>PennyWise</title><p>{message}</p>"
            ).encode()
            self.send_response(200 if ok else 400)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args: Any) -> None:
            pass  # the query string holds the one-time code

    try:
        server = HTTPServer(("127.0.0.1", PORT), Handler)
    except OSError as e:
        raise BrokerError(
            f"Port {PORT} is in use, so Groww sign-in can't finish. "
            "Close any other app that is connecting to Groww, then try again."
        ) from e
    server.timeout = 1
    _listener = server

    def serve() -> None:
        global _listener
        deadline = time.time() + PENDING_TTL_S
        try:
            time.sleep(0.1)  # let start() record the pending sign-in
            while (pending := _pending) and time.time() < max(deadline, pending["deadline"]):
                server.handle_request()
        finally:
            _listener = None
            server.server_close()

    threading.Thread(target=serve, daemon=True).start()


class GrowwAccount(Broker):
    name = "groww"
    label = "Groww"

    @classmethod
    def is_linked(cls) -> bool:
        state = creds_mod.get_account_session(cls.name)
        return bool(state.get("access_token")) and time.time() < state["expires_at"] - 60

    @classmethod
    def disconnect(cls) -> None:
        """Forget the login. Groww has no way for us to end it on their side."""
        creds_mod.set_account_session(cls.name, {})
        creds_mod.mark_sources_changed()

    def __init__(self) -> None:
        if not self.is_linked():
            raise login_required(self.name, "The Groww login has expired.")
        self._token = creds_mod.get_account_session(self.name)["access_token"]

    def _call(self, tool: str, args: dict) -> Any:
        try:
            return call_tool(MCP_URL, tool, args, label=self.label, token=self._token)
        except HostedAuthError:
            self.disconnect()
            raise login_required(self.name, "The Groww login has expired.") from None

    def holdings(self) -> list[dict]:
        columns = {"extra_cols": ["quantity", "average_price"]}
        data = self._call("get_equity_portfolio_holdings", columns)
        return normalise(data, label=self.label, what="holdings")

    def positions(self) -> list[dict]:
        # "retrun_cols" is Groww's spelling.
        columns = {"retrun_cols": ["net_price"]}
        data = self._call("get_my_trading_positions_today", columns)
        return normalise(data, label=self.label, what="positions")

    def todays_trades(self) -> list[dict]:
        data = self._call("get_my_trading_positions_today", {"retrun_cols": []})
        result = data.get("result") if isinstance(data, dict) else None
        rows = result.get("positions") if isinstance(result, dict) else None
        if not isinstance(rows, list):
            raise BrokerError("Groww returned today's trades in a format PennyWise doesn't recognise.")
        out = []
        for r in rows:
            # MIS and F&O never become holdings.
            if r.get("segment") != "CASH" or r.get("product") not in ("CNC", "MTF"):
                continue
            for side, quantity, price in (
                ("BUY", r.get("credit_quantity"), r.get("buying_price")),
                ("SELL", r.get("debit_quantity"), r.get("selling_price")),
            ):
                if to_float(quantity) and to_float(price):
                    out.append({
                        "symbol": r["trading_symbol"], "isin": r.get("symbol_isin"), "side": side,
                        "quantity": to_float(quantity), "price": to_float(price),
                        "ltp": to_float(r.get("last_traded_price")),
                    })
        return out

    def ltp(self, symbols: list[str]) -> dict[str, float]:
        data = self._call("get_ltp", {"search_queries": symbols})
        result = data.get("result") if isinstance(data, dict) else None
        quotes = result.get("ltp_results") if isinstance(result, dict) else None
        if not isinstance(quotes, dict):
            raise BrokerError("Groww returned prices in a format PennyWise doesn't recognise.")
        # This is a text search, so "INFY" also returns other companies whose
        # names contain "infra". Keep only exact NSE symbols.
        wanted, out = set(symbols), {}
        for key, quote in quotes.items():
            price = to_float(quote.get("ltp"))
            if key.startswith("NSE") and quote.get("symbol") in wanted and price:
                out[quote["symbol"]] = price
        return out

    def close(self) -> None:
        pass
