"""Kotak Neo through its official hosted MCP server.

Sign-in is a QR scan in the Kotak Neo app: no API key, MPIN or TOTP reaches
PennyWise. Kotak's server is read-only; it has no order tools.
"""
from __future__ import annotations

import csv
import io
import re
from typing import Any

from pennywise import credentials as creds_mod
from pennywise.analytics.classification import asset_class
from pennywise.connectors.broker import Broker, BrokerError, login_required, to_float
from pennywise.connectors.hosted import HostedAuthError, call_tool, normalise

_EXPIRED = re.compile(r"session\s+(has\s+)?expired|please\s+login|invalid\s+session", re.I)
_EMPTY = re.compile(r"\bno\s+(\w+\s+)?(data|holdings?|positions?|records?)\b", re.I)
_LINK = re.compile(r"https://[^\s\"'<>)\]]+")
_SESSION_ID = re.compile(r"session_?id[\"'\s:=]+([\w.\-]{8,})", re.I)


# Column names in Kotak's holdings table, as of December 2026.
_TICKER, _NAME, _TYPE, _SUBTYPE = "Stock Ticker", "Stock Name", "Instrument Type", "Security Type"
_QTY, _AVG, _PRICE = "Shares Owned", "Average Purchase Price", "Current Price"


def _table(data: Any) -> list[dict] | None:
    """Kotak sends holdings as CSV text. None if this isn't that table."""
    if not isinstance(data, str):
        return None
    reader = csv.DictReader(io.StringIO(data))
    if not {_TICKER, _NAME, _QTY, _AVG, _PRICE} <= set(reader.fieldnames or []):
        return None
    return list(reader)


def _no_data(data: Any) -> bool:
    """Whether Kotak is saying the account has nothing here, rather than failing."""
    if isinstance(data, list) and len(data) == 1:
        data = data[0]
    if isinstance(data, dict):
        data = f"{data.get('errMsg', '')} {data.get('desc', '')}"
    return isinstance(data, str) and bool(_EMPTY.search(data)) and not _EXPIRED.search(data)


def _holding(row: dict) -> dict:
    kind, subtype = row.get(_TYPE, ""), row.get(_SUBTYPE, "")
    ticker, name = row[_TICKER].strip().upper(), row[_NAME].strip()
    quantity = to_float(row[_QTY])
    fund = "mutual fund" in kind.lower()
    # Mutual funds have no ticker ("-"), so their name identifies them.
    symbol = name if fund or ticker in ("", "-") else ticker.removesuffix("-EQ")
    if not symbol or quantity is None:
        raise BrokerError("Kotak Neo returned a holding without a name or quantity.")
    out = {
        "symbol": symbol,
        "name": name,
        "quantity": quantity,
        "avg_price": to_float(row[_AVG]),
        "kotak_price": to_float(row[_PRICE]),
    }
    if fund:
        out["asset_class"] = "mutual_fund"
    elif subtype.upper() == "ETF":
        metal = asset_class(symbol) == "gold_silver" or re.search(r"\b(gold|silver)\b", name, re.I)
        out["asset_class"] = "gold_silver" if metal else "etf"
    return out


def _find(data: Any, key: str) -> Any:
    if isinstance(data, dict):
        for k, v in data.items():
            if str(k).lower().replace("_", "") == key and v:
                return v
        data = list(data.values())
    if isinstance(data, list):
        return next((hit for v in data if (hit := _find(v, key))), None)
    return None


class KotakConnector(Broker):
    name = "kotak"
    label = "Kotak Neo"
    url = "https://neo.kotaksecurities.com/mcp-server/mcp"

    @classmethod
    def is_linked(cls) -> bool:
        return bool(creds_mod.get_account_session(cls.name).get("session_id"))

    @classmethod
    def connect(cls, client_code: str | None = None) -> dict:
        """Start signing in. Returns ``{"link", "instructions"}`` for the user."""
        state = creds_mod.get_account_session(cls.name)
        ucc = (client_code or state.get("ucc") or "").strip().upper()
        if not re.fullmatch(r"[A-Z0-9]{5}", ucc):
            got = f" That was {len(ucc)} characters." if ucc else ""
            raise BrokerError(
                "Kotak Neo needs your client code (UCC): exactly 5 letters or numbers, no "
                f"spaces.{got} It is in the Kotak Neo app under Profile. It isn't your mobile "
                "number, PAN or demat account number."
            )
        data = call_tool(cls.url, "get_login", {"ucc": ucc}, label=cls.label)
        session_id = _find(data, "sessionid")
        if not session_id and (m := _SESSION_ID.search(str(data))):
            session_id = m.group(1)
        link = _LINK.search(str(data))
        if not session_id or not link:
            raise BrokerError("Kotak Neo did not return a sign-in link. Check the client code.")
        creds_mod.set_account_session(cls.name, {"ucc": ucc, "pending": str(session_id)})
        return {
            "link": link.group(0),
            "instructions": (
                "In the Kotak Neo mobile app, go to Profile > Web Login and scan the QR code on "
                "the page that opened. If it didn't open, use the link on a computer."
            ),
        }

    @classmethod
    def is_pending(cls) -> bool:
        """True while a sign-in is waiting for the user to scan the code."""
        return bool(creds_mod.get_account_session(cls.name).get("pending"))

    @classmethod
    def finish_connect(cls) -> bool:
        """True once signed in; False while the user still has to scan."""
        state = creds_mod.get_account_session(cls.name)
        if state.get("session_id"):
            return True
        if not state.get("pending"):
            return False
        session = {"sessionid": state["pending"]}
        reply = call_tool(cls.url, "validate_login", session, label=cls.label)
        if not (isinstance(reply, dict) and str(reply.get("message", "")).lower() == "success"):
            # Kotak confirms a scan only once. If that reply was missed, reading
            # the account still proves the session is good.
            data = call_tool(cls.url, "get_holdings", session, label=cls.label)
            if _no_data(data) is False and _table(data) is None:
                return False
        creds_mod.set_account_session(
            cls.name, {"ucc": state["ucc"], "session_id": state["pending"]}
        )
        creds_mod.mark_sources_changed()
        return True

    @classmethod
    def disconnect(cls) -> None:
        """End the session and forget it."""
        state = creds_mod.get_account_session(cls.name)
        # Forget it locally first: that must happen even if Kotak is down.
        creds_mod.set_account_session(cls.name, {})
        creds_mod.mark_sources_changed()
        if state.get("session_id"):
            call_tool(cls.url, "get_logout", {"sessionid": state["session_id"]}, label=cls.label)

    def __init__(self) -> None:
        self._state = creds_mod.get_account_session(self.name)
        if not self._state.get("session_id"):
            raise login_required(self.name, "Kotak Neo is not connected.")
        self._prices: dict[str, float] = {}

    def _read(self, tool: str) -> Any:
        try:
            data = call_tool(
                self.url, tool, {"sessionid": self._state["session_id"]}, label=self.label
            )
            expired = isinstance(data, str) and _EXPIRED.search(data)
        except HostedAuthError:
            expired = True
        if expired:
            # Keep the client code so signing in again is a single step.
            creds_mod.set_account_session(self.name, {"ucc": self._state["ucc"]})
            raise login_required(self.name, "The Kotak Neo session has expired.")
        return data

    def holdings(self) -> list[dict]:
        data = self._read("get_holdings")
        rows = _table(data)
        if rows is None:
            if _no_data(data):
                return []
            raise BrokerError("Kotak Neo returned holdings in a format PennyWise doesn't recognise.")
        out = [_holding(r) for r in rows]
        self._prices = {h["symbol"]: p for h in out if (p := h.pop("kotak_price"))}
        return out

    def positions(self) -> list[dict]:
        data = self._read("get_positions")
        return [] if _no_data(data) else normalise(data, label=self.label, what="positions")

    def todays_trades(self) -> list[dict]:
        data = self._read("get_trade_book")
        if _no_data(data):
            return []
        # Not seen with real trades yet, so say so instead of guessing at fields.
        raise BrokerError("Kotak Neo shows trades today, but PennyWise can't read them yet.")

    def ltp(self, symbols: list[str]) -> dict[str, float]:
        # Holdings come with prices. Anything else would need one call per share,
        # by a token we'd have to look up first, so ``prices`` uses yfinance.
        return {s: self._prices[s] for s in symbols if s in self._prices}

    def close(self) -> None:
        pass
