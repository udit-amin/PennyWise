"""One MCP sub-server per broker, sharing the same data tools.

A broker's server works on its own (``pennywise mcp --only kotak``) or mounted
under the PennyWise server, where its tools gain the broker's name as a prefix.
They differ only in how the account is linked: both sign in from the chat, and
Groww can also take holdings the assistant read from a statement.
"""
from __future__ import annotations

from typing import Annotated

from fastmcp import FastMCP
from pydantic import Field

from pennywise.connectors import groww_account
from pennywise.connectors.groww_account import GrowwAccount
from pennywise.connectors.groww_import import GrowwImport, ImportedHolding
from pennywise.connectors.kotak import KotakConnector
from pennywise.connectors.registry import BROKERS, linked_source, open_broker
from pennywise.credentials import get_account_session
from pennywise.signin import open_page, wait_until

READ_ONLY = {"readOnlyHint": True, "openWorldHint": True}
# Linking changes what PennyWise remembers, never the brokerage account.
SESSION = {"readOnlyHint": False, "destructiveHint": False, "openWorldHint": True}

# Longest a status call waits for the user. Assistants give up on a tool at about a minute.
WAIT_S = 45
NEXT = (
    "Tell the user what to do, then call the status tool straight away. It waits and notices by "
    "itself when they finish, so don't ask them to say they're done. If it returns connected "
    "false, call it again, up to four times."
)

KOTAK_INSTRUCTIONS = (
    "Read-only access to the user's Kotak Neo account. If it is not connected or the session "
    "expired, call connect, tell the user to scan the code, then call status, which waits for "
    "them, and carry on with what they asked. Never ask for passwords, PINs or OTPs."
)
GROWW_INSTRUCTIONS = (
    "Read-only access to the user's Groww account. If it is not connected or the login expired "
    "(it does so at 6 AM India time every day), call connect, then call "
    "status, which waits for them, and carry on with what they asked. Never ask for passwords, PINs or OTPs. If they "
    "can't sign in, read a holdings statement or screenshot they share and pass every holding "
    "to import_holdings, copying numbers exactly."
)


def broker_server(name: str) -> FastMCP:
    label = BROKERS[name][0].label
    server = FastMCP(
        f"pennywise-{name}",
        instructions=KOTAK_INSTRUCTIONS if name == "kotak" else GROWW_INSTRUCTIONS,
    )
    if name == "kotak":
        _add_kotak_link(server)
    else:
        _add_groww_link(server)

    @server.tool(
        description=(
            f"The user's {label} holdings as PennyWise sees them: quantity, average cost and "
            "latest price. ltp_source says where a price came from; yfinance can be delayed."
        ),
        annotations={"title": f"{label} holdings", **READ_ONLY},
    )
    def holdings() -> list[dict]:
        with open_broker(name) as b:
            return b.holdings_with_ltp()

    @server.tool(
        description=f"Open positions in the user's {label} account.",
        annotations={"title": f"{label} positions", **READ_ONLY},
    )
    def positions() -> list[dict]:
        with open_broker(name) as b:
            return b.positions()

    @server.tool(
        description=(
            "Latest price for NSE symbols such as RELIANCE or INFY. Symbols with no price are "
            "left out. Prices with source yfinance can be delayed."
        ),
        annotations={"title": f"{label} prices", **READ_ONLY},
    )
    def prices(symbols: list[str]) -> dict[str, dict]:
        with open_broker(name) as b:
            return b.prices([s.strip().upper() for s in symbols])

    return server


def _status(name: str) -> dict:
    return {"connected": linked_source(name) is not None}


def _add_kotak_link(server: FastMCP) -> None:
    @server.tool(annotations={"title": "Connect Kotak Neo", **SESSION})
    def connect(client_code: str | None = None) -> dict:
        """Sign in to Kotak Neo. Opens a page with a QR code on the user's computer. Call it
        with no arguments first; only if it asks, get their 5-character client code (UCC) and
        pass it as client_code. That is needed once and remembered afterwards."""
        started = KotakConnector.connect(client_code)
        return {
            "status": "waiting_for_user",
            "page_opened_on_computer": open_page(started["link"]),
            **started,
            "next": NEXT,
        }

    @server.tool(annotations={"title": "Kotak Neo status", **SESSION})
    def status() -> dict:
        """Whether Kotak Neo is connected. If a sign-in is in progress, waits up to 45
        seconds for the user to finish it."""
        if KotakConnector.is_pending():
            wait_until(KotakConnector.finish_connect, WAIT_S)
        return _status("kotak")

    @server.tool(annotations={"title": "Disconnect Kotak Neo", **SESSION})
    def disconnect() -> dict:
        """Sign out of Kotak Neo and forget the session."""
        KotakConnector.disconnect()
        return _status("kotak")


def _add_groww_link(server: FastMCP) -> None:
    @server.tool(annotations={"title": "Connect Groww", **SESSION})
    def connect() -> dict:
        """Sign in to Groww. Opens Groww's sign-in page on the user's computer. A login that
        still works is reused, because Groww allows only 5 at a time."""
        if GrowwAccount.is_linked():
            return {"status": "already_connected", **_groww_status()}
        link = groww_account.start()
        return {
            "status": "waiting_for_user",
            "page_opened_on_computer": open_page(link),
            "link": link,
            "instructions": (
                "Sign in to Groww on the page that opened and press Allow. If it didn't open, use "
                "the link on the computer running PennyWise. Groww's page also lists permission "
                "to place orders; PennyWise only reads."
            ),
            "if_groww_says_session_limit": (
                "Groww allows 5 logins at a time and should free them after 6 AM India time. Don't "
                "start another. Offer to work from a holdings statement until then."
            ),
            "next": NEXT,
        }

    @server.tool(annotations={"title": "Import Groww holdings", **SESSION})
    def import_holdings(
        holdings: Annotated[list[ImportedHolding], Field(min_length=1, max_length=1000)],
    ) -> dict:
        """Give PennyWise the user's Groww holdings, read from a statement,
        screenshot or Groww connector.

        Pass every holding in one call: this replaces the previous import. Copy
        numbers exactly and leave out what the source doesn't show; never
        estimate. The totals in the reply are for checking
        against Groww's own figures.
        """
        GrowwImport.save(holdings)
        return {
            **_groww_status(),
            "imported": len(holdings),
            "total_quantity": sum(h.quantity for h in holdings),
            "total_invested": round(sum(h.quantity * (h.avg_price or 0) for h in holdings), 2),
            "without_avg_price": [h.symbol for h in holdings if h.avg_price is None],
        }

    @server.tool(annotations={"title": "Groww status", **READ_ONLY})
    def status() -> dict:
        """Whether Groww is connected: by login, or by an import and when it was made. If a
        sign-in is in progress, waits up to 45 seconds for the user to finish it."""
        if groww_account.is_pending():
            wait_until(lambda: not groww_account.is_pending(), WAIT_S, every=1)
        return _groww_status()

    @server.tool(annotations={"title": "Disconnect Groww", **SESSION})
    def disconnect() -> dict:
        """Forget the Groww login and any imported holdings. Only when the user clearly asks:
        this doesn't free the login at Groww, which allows 5 at a time until 6 AM."""
        GrowwAccount.disconnect()
        GrowwImport.clear()
        return _groww_status()


def _groww_status() -> dict:
    source = linked_source("groww")
    return {
        "connected": source is not None,
        "method": {GrowwAccount: "login", GrowwImport: "import"}.get(source),
        "imported_at": GrowwImport.imported_at(),
        "last_sign_in_error": get_account_session("groww").get("error"),
    }
