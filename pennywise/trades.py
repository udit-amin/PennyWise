"""The user's own trade history, from the report their broker lets them download.

Groww's login doesn't expose past trades, but its app does: Profile > Reports >
Transactions > Stocks - Order history. PennyWise reads a report only when the user
hands it over; it never looks for files itself. Only the trade rows are kept, not the
name and client code at the top.
"""
from __future__ import annotations

import csv
import io
import warnings
from datetime import date, datetime
from pathlib import Path

from pennywise import credentials as creds_mod
from pennywise.connectors.broker import BrokerError

HOW_TO_GET = (
    "In Groww: Profile > Reports > Transactions > Stocks - Order history. Choose from before "
    "your first purchase until today, and download it."
)
_COLUMNS = {
    "symbol": "symbol", "isin": "isin", "type": "side", "quantity": "quantity",
    "value": "value", "execution date and time": "date", "order status": "status",
}
_DATE_FORMATS = ("%d-%m-%Y %I:%M %p", "%d-%m-%Y %H:%M", "%d-%m-%Y", "%Y-%m-%d")


def _rows(path: Path) -> list[list]:
    if path.suffix.lower() == ".csv":
        with path.open(newline="", encoding="utf-8-sig") as f:
            return list(csv.reader(f))
    import openpyxl

    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        sheet = openpyxl.load_workbook(path, data_only=True).active
    return [list(r) for r in sheet.iter_rows(values_only=True)]


def _date(value: object) -> date:
    if isinstance(value, datetime):
        return value.date()
    for fmt in _DATE_FORMATS:
        try:
            return datetime.strptime(str(value).strip(), fmt).date()
        except ValueError:
            continue
    raise BrokerError("The order history has a date PennyWise can't read.")


def read_order_history_file(path: Path) -> list[dict]:
    if path.suffix.lower() not in (".xlsx", ".csv") or not path.is_file():
        raise BrokerError(f"That isn't an order history file (.xlsx or .csv). {HOW_TO_GET}")
    try:
        rows = _rows(path)
    except Exception as e:  # openpyxl raises many types, including for locked files
        raise BrokerError(
            "PennyWise couldn't open that file. If it asks for a password, open it yourself, "
            "save a copy without one and try again. Don't share the password in the chat."
        ) from e
    return _parse(rows)


def read_order_history_text(text: str) -> list[dict]:
    """The same report as CSV text, for a file the user attached to the chat."""
    return _parse(list(csv.reader(io.StringIO(text))))


def _parse(rows: list[list]) -> list[dict]:
    header, start = None, 0
    for i, row in enumerate(rows):
        names = [str(c or "").strip().lower() for c in row]
        if {"isin", "type", "quantity", "value"} <= set(names):
            header, start = names, i + 1
            break
    if header is None or "execution date and time" not in header:
        raise BrokerError(f"That file has no trade list in it. {HOW_TO_GET}")
    index = {ours: header.index(theirs) for theirs, ours in _COLUMNS.items() if theirs in header}
    trades = []
    for row in rows[start:]:
        if not any(row) or not row[index["isin"]]:
            continue
        if "status" in index and str(row[index["status"]]).strip().lower() != "executed":
            continue
        side = str(row[index["side"]]).strip().upper()
        try:
            quantity, value = (
                float(str(row[index[k]]).replace(",", "")) for k in ("quantity", "value")
            )
        except (TypeError, ValueError) as e:
            raise BrokerError("The order history has an amount PennyWise can't read.") from e
        if side not in ("BUY", "SELL") or quantity <= 0:
            raise BrokerError("The order history has a trade PennyWise doesn't recognise.")
        trades.append({
            "symbol": str(row[index["symbol"]]).strip().upper().removesuffix("-EQ"),
            "isin": str(row[index["isin"]]).strip().upper(),
            "side": side, "quantity": quantity, "value": value, "date": _date(row[index["date"]]),
        })
    if not trades:
        raise BrokerError(f"That file has no completed trades. {HOW_TO_GET}")
    return trades


def save(trades: list[dict]) -> None:
    creds_mod.update(trades=[{**t, "date": t["date"].isoformat()} for t in trades])


def load() -> list[dict]:
    stored = creds_mod.load().get("trades") or []
    return [{**t, "date": date.fromisoformat(t["date"])} for t in stored]


def with_logged(imported: list[dict]) -> list[dict]:
    """The imported report plus trades PennyWise has since seen at the brokers.

    Only later days are added, so a trade is never counted twice.
    """
    from pennywise import tracker

    if not imported:
        return []
    last = max(t["date"] for t in imported)
    keys = ("symbol", "isin", "side", "quantity", "value", "date")
    return imported + [
        {k: t[k] for k in keys} for t in tracker.logged_trades() if t["date"] > last
    ]
