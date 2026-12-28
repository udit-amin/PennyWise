"""Broker sign-in for the command line. In chat: ``groww_connect``, ``kotak_connect``."""
from __future__ import annotations

import re
import time

from rich.console import Console
from rich.prompt import Prompt

from pennywise import credentials as creds_mod
from pennywise.connectors import groww_account
from pennywise.connectors.broker import BrokerError
from pennywise.connectors.kotak import KotakConnector
from pennywise.signin import open_page, wait_until


def login_kotak(console: Console) -> None:
    """Show Kotak's sign-in page and finish once the user has scanned the code."""
    code = None
    while not code and not creds_mod.get_account_session("kotak").get("ucc"):
        typed = Prompt.ask("Kotak Neo client code (5 characters, in the app under Profile)")
        if re.fullmatch(r"[A-Za-z0-9]{5}", typed.strip()):
            code = typed.strip()
        else:
            console.print(
                f"[yellow]That was {len(typed.strip())} characters. It should be exactly 5 "
                "letters or numbers.[/yellow] It isn't your mobile number, PAN or demat number. "
                "Press Ctrl-C to stop.\n"
            )
    try:
        started = KotakConnector.connect(code)
        console.print(f"\n{started['instructions']}\n")
        # soft_wrap keeps the link in one piece so it stays clickable.
        console.print(started["link"], soft_wrap=True, markup=False)
        open_page(started["link"])
        console.print("\n[dim]Waiting for you to scan it…[/dim]")
        connected = wait_until(KotakConnector.finish_connect, 300)
    except BrokerError as e:
        console.print(f"[red]{e}[/red]")
        raise SystemExit(1)
    if not connected:
        console.print("[red]Kotak Neo sign-in didn't complete. Please try again.[/red]")
        raise SystemExit(1)
    console.print("\n[bold green]Kotak Neo connected.[/bold green]\n")


def login_groww(console: Console) -> None:
    """Open Groww's sign-in page and wait for the user to approve."""
    account = groww_account.GrowwAccount
    if account.is_linked():
        # Groww allows only 5 logins at a time, so don't use up another.
        console.print("Groww is already connected.")
        return
    try:
        link = groww_account.start()
    except BrokerError as e:
        console.print(f"[red]{e}[/red]")
        raise SystemExit(1)
    console.print("\nSign in to Groww in your browser and press Allow.\n")
    console.print(link, soft_wrap=True, markup=False)
    open_page(link)
    deadline = time.time() + groww_account.PENDING_TTL_S
    while time.time() < deadline and not account.is_linked():
        if error := creds_mod.get_account_session("groww").get("error"):
            console.print(f"[red]{error}[/red]")
            raise SystemExit(1)
        time.sleep(1)
    if not account.is_linked():
        console.print("[red]Groww sign-in didn't complete. Please try again.[/red]")
        raise SystemExit(1)
    console.print("\n[bold green]Groww connected.[/bold green] The login lasts until 6 AM India time.\n")
