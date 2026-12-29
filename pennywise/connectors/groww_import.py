"""Groww holdings handed over by the assistant.

Groww only lets a fixed list of apps use its account login, so PennyWise can't
sign in itself. Instead the assistant reads the holdings from a statement or
screenshot the user shares, or from a Groww connector, and passes them to us.
"""
from __future__ import annotations

import time
from datetime import datetime, timezone

from pydantic import BaseModel, Field, field_validator

from pennywise import credentials as creds_mod
from pennywise.connectors.broker import Broker, BrokerError, login_required

# Quantities change when the user trades, so an old import must not pass for
# the current portfolio.
MAX_AGE_S = 12 * 60 * 60


class ImportedHolding(BaseModel):
    symbol: str = Field(
        description="NSE trading symbol, e.g. INFY", pattern=r"^[A-Za-z0-9][A-Za-z0-9&_.\-]{0,29}$"
    )
    quantity: float = Field(gt=0, allow_inf_nan=False)
    avg_price: float | None = Field(
        default=None, ge=0, allow_inf_nan=False,
        description="Average buy price per share in rupees. Omit if unknown; never estimate.",
    )
    ltp: float | None = Field(
        default=None, gt=0, allow_inf_nan=False,
        description="Latest price per share, only if the source shows one.",
    )

    @field_validator("symbol")
    @classmethod
    def _plain_symbol(cls, v: str) -> str:
        return v.upper().removesuffix("-EQ")


class GrowwImport(Broker):
    name = "groww"
    label = "Groww"
    has_positions = False

    @classmethod
    def _load(cls) -> dict:
        data = creds_mod.load().get("groww_import") or {}
        fresh = data and time.time() - data.get("imported_at", 0) < MAX_AGE_S
        return data if fresh else {}

    @classmethod
    def is_linked(cls) -> bool:
        return bool(cls._load())

    @classmethod
    def imported_at(cls) -> str | None:
        at = cls._load().get("imported_at")
        return datetime.fromtimestamp(at, timezone.utc).isoformat(timespec="seconds") if at else None

    @classmethod
    def save(cls, holdings: list[ImportedHolding]) -> None:
        """Replace whatever was imported before with this complete list."""
        creds_mod.update(groww_import={
            "imported_at": time.time(),
            "holdings": [h.model_dump() for h in holdings],
        })
        creds_mod.mark_sources_changed()

    @classmethod
    def clear(cls) -> None:
        creds_mod.update(groww_import=None)
        creds_mod.mark_sources_changed()

    def __init__(self) -> None:
        data = self._load()
        if not data:
            raise login_required("groww", "There are no recent Groww holdings.")
        self._holdings = data["holdings"]

    def holdings(self) -> list[dict]:
        return [{k: h[k] for k in ("symbol", "quantity", "avg_price")} for h in self._holdings]

    def positions(self) -> list[dict]:
        raise BrokerError("Positions aren't imported. See the Groww app.")

    def ltp(self, symbols: list[str]) -> dict[str, float]:
        known = {h["symbol"]: h["ltp"] for h in self._holdings if h.get("ltp")}
        return {s: known[s] for s in symbols if s in known}

    def close(self) -> None:
        pass
