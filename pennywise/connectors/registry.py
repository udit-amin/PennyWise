"""Which brokers PennyWise knows, and how to open the one a user has linked."""
from __future__ import annotations

import pennywise.config  # noqa: F401  (loads .env before credentials are read)
from pennywise.connectors.broker import Broker, BrokerLoginRequired, login_required
from pennywise.connectors.groww_account import GrowwAccount
from pennywise.connectors.groww_import import GrowwImport
from pennywise.connectors.kotak import KotakConnector

# Ways to reach each broker, best first: a live login beats an import.
BROKERS: dict[str, tuple[type[Broker], ...]] = {
    "groww": (GrowwAccount, GrowwImport),
    "kotak": (KotakConnector,),
}


def linked_source(name: str) -> type[Broker] | None:
    return next((source for source in BROKERS[name] if source.is_linked()), None)


def open_broker(name: str) -> Broker:
    source = linked_source(name)
    if source is None:
        raise login_required(name, f"{BROKERS[name][0].label} is not connected.")
    return source()


def linked_brokers() -> list[str]:
    return [name for name in BROKERS if linked_source(name)]


def require_linked_brokers() -> list[str]:
    linked = linked_brokers()
    if not linked:
        reasons = [str(login_required(n, f"{BROKERS[n][0].label}:")) for n in BROKERS]
        raise BrokerLoginRequired("No brokerage account is connected.\n" + "\n".join(reasons))
    return linked
