"""The contract every broker connector implements.

A broker is read-only by design: holdings, positions and prices. Nothing here
(or in any subclass) places, modifies or cancels orders.

Everything above this layer — snapshot, risk, chat, the MCP sub-servers —
works against ``Broker``, so adding a broker means writing one subclass and
listing it in ``pennywise.connectors.registry``.
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any


class BrokerError(RuntimeError):
    """A broker call failed. The message is safe to show to the user."""


class BrokerLoginRequired(BrokerError):
    """No usable credentials: the user has to link (or re-link) the account."""


def to_float(value: Any) -> float | None:
    """Parse a broker's number-or-string field; blank and junk become None."""
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


_HOW_TO_LINK = {
    "groww": (
        "In a chat: use the groww connect tool. In a terminal: `pennywise login groww`. "
        "If signing in isn't possible, read a holdings statement or screenshot the user shares "
        "and pass every holding to the groww import_holdings tool."
    ),
    "kotak": (
        "In a chat: use the kotak connect tool. In a terminal: `pennywise login kotak`."
    ),
}


def login_required(name: str, reason: str) -> BrokerLoginRequired:
    """One wording for "link this broker", understood in a chat and a terminal."""
    return BrokerLoginRequired(f"{reason} {_HOW_TO_LINK[name]}")


class Broker(ABC):
    """Read-only view of one brokerage account."""

    name: str  # slug used for tool namespaces and credentials, e.g. "groww"
    label: str  # human-readable, e.g. "Groww"
    has_positions = True  # False when this source only knows holdings
    ltp_batch = 50  # max symbols per price request

    @classmethod
    @abstractmethod
    def is_linked(cls) -> bool:
        """True when credentials exist (they may still need refreshing)."""

    @abstractmethod
    def holdings(self) -> list[dict]:
        """Delivery holdings; each row has at least symbol, quantity, avg_price."""

    @abstractmethod
    def positions(self) -> list[dict]:
        """Open positions; each row has at least symbol, quantity."""

    def todays_trades(self) -> list[dict]:
        """Delivery trades made today: symbol, isin, side, quantity, price, ltp.

        Bought shares only join ``holdings`` after settlement, usually the next
        trading day. Until then this is the only place they show.
        """
        return []

    @abstractmethod
    def ltp(self, symbols: list[str]) -> dict[str, float]:
        """Last traded price per NSE symbol. Unknown symbols are omitted."""

    @abstractmethod
    def close(self) -> None: ...

    def __enter__(self):
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    def prices(self, symbols: list[str], *, batch: int | None = None) -> dict[str, dict]:
        """``{symbol: {"ltp", "source"}}``, from the broker, then yfinance.

        Symbols the broker gives no price for fall back to yfinance, whose prices
        may be delayed;
        ``source`` says which one answered. Symbols neither knows are omitted.
        """
        size = batch or self.ltp_batch
        out: dict[str, dict] = {}
        for i in range(0, len(symbols), size):
            try:
                found = self.ltp(symbols[i : i + size])
            except BrokerError:
                continue
            out.update({s: {"ltp": p, "source": self.name} for s, p in found.items()})
        missing = [s for s in symbols if s not in out]
        if missing:
            # Imported lazily: yfinance is slow to import.
            from pennywise.connectors.yfinance_client import YFinanceClient

            try:
                found = YFinanceClient().last_prices(missing)
            except Exception:
                found = {}
            out.update({s: {"ltp": p, "source": "yfinance"} for s, p in found.items()})
        return out

    def holdings_with_ltp(self, *, batch: int | None = None) -> list[dict]:
        """Holdings with ``ltp`` and ``ltp_source`` per row (None if unpriced)."""
        rows = self.holdings()
        prices = self.prices([h["symbol"] for h in rows if h.get("symbol")], batch=batch)
        for h in rows:
            price = prices.get(h.get("symbol"), {})
            h["ltp"] = price.get("ltp")
            h["ltp_source"] = price.get("source")
        return rows
