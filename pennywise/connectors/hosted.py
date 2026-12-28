"""Client for a broker's own hosted MCP server.

Groww and Kotak Neo run official MCP servers that the user signs in to with
their normal login. We call them ourselves instead of proxying them to the
assistant, because their raw output is not ours to vouch for: tool descriptions carry instructions aimed at the model (e.g. "always
prominently display BUY recommendations") and session ids travel through the
chat. Only data we have parsed and renamed leaves this layer.
"""
from __future__ import annotations

import asyncio
import json
from typing import Any

from pennywise.connectors.broker import BrokerError, to_float

_SYMBOL = ("symbol", "trading_symbol", "tradingsymbol", "nse_symbol", "display_symbol",
           "displaysymbol", "trdsym", "sym", "stock_symbol")
_QUANTITY = ("quantity", "qty", "net_quantity", "netqty", "total_quantity", "holding_quantity")
_AVG_PRICE = ("average_price", "averageprice", "avg_price", "avgprice", "net_price",
              "buy_average", "average_buy_price")
_PASS_THROUGH = {
    "product": ("product", "prod"),
    "exchange": ("exchange", "exchange_segment", "exchangesegment", "exseg"),
    "isin": ("symbol_isin", "isin"),
    "instrument_type": ("instrument_type", "instrumenttype"),
}


class HostedAuthError(Exception):
    """The hosted server refused our session."""


def _status_codes(e: BaseException) -> set[int]:
    """HTTP statuses anywhere in an exception's causes or group members."""
    seen, stack, codes = set(), [e], set()
    while stack:
        cur = stack.pop()
        if cur is None or id(cur) in seen:
            continue
        seen.add(id(cur))
        code = getattr(getattr(cur, "response", None), "status_code", None)
        if code:
            codes.add(code)
        stack += [cur.__cause__, cur.__context__, *getattr(cur, "exceptions", ())]
    return codes


def _run(url: str, token: str | None, label: str, action: Any) -> Any:
    from fastmcp import Client  # slow import, only needed on a live call

    async def go() -> Any:
        async with Client(url, auth=token, timeout=30) as client:
            return await action(client)

    try:
        return asyncio.run(go())
    except Exception as e:
        if _status_codes(e) & {401, 403}:
            raise HostedAuthError from e
        raise BrokerError(f"{label} could not be reached ({type(e).__name__}).") from e


def call_tool(url: str, tool: str, args: dict, *, label: str, token: str | None = None) -> Any:
    """Call one hosted tool. Returns parsed JSON, or the text if it isn't JSON."""
    result = _run(url, token, label, lambda c: c.call_tool_mcp(tool, args))
    text = "\n".join(t for c in result.content if (t := getattr(c, "text", None)))
    if result.isError:
        raise BrokerError(f"{label} {tool} failed: {text[:200] or 'unknown error'}")
    if result.structuredContent is not None:
        return result.structuredContent
    try:
        return json.loads(text)
    except ValueError:
        return text


def _find_rows(data: Any) -> list[dict] | None:
    """The first list of records in a response, however deeply it is wrapped."""
    if isinstance(data, str):
        try:
            data = json.loads(data)
        except ValueError:
            return None
    if isinstance(data, list):
        if all(isinstance(r, dict) for r in data):
            return data
        return None
    if isinstance(data, dict):
        for value in data.values():
            if isinstance(value, (list, dict, str)):
                rows = _find_rows(value)
                if rows is not None:
                    return rows
    return None


def normalise(data: Any, *, label: str, what: str) -> list[dict]:
    """Turn a hosted response into PennyWise rows (symbol, quantity, avg_price).

    Raises when the shape isn't recognised. A guess here would become a wrong
    portfolio, so an unknown format has to fail loudly. The error names fields,
    never values.
    """
    rows = _find_rows(data)
    if rows is None:
        raise BrokerError(f"{label} returned {what} in a format PennyWise doesn't recognise.")
    out = []
    for raw in rows:
        fields = {str(k).lower(): v for k, v in raw.items()}

        def pick(names: tuple[str, ...]) -> Any:
            return next((fields[n] for n in names if fields.get(n) not in (None, "")), None)

        symbol, quantity = pick(_SYMBOL), to_float(pick(_QUANTITY))
        if not symbol or quantity is None:
            raise BrokerError(
                f"{label} returned {what} without a recognisable symbol or quantity "
                f"(fields: {', '.join(sorted(fields))})."
            )
        out.append({
            "symbol": str(symbol).strip().upper().removesuffix("-EQ"),
            "quantity": quantity,
            "avg_price": to_float(pick(_AVG_PRICE)),
            **{key: pick(names) for key, names in _PASS_THROUGH.items()},
        })
    return out
