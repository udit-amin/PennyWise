"""The hands-free part of signing in: open the page, notice when it's done."""
from __future__ import annotations

import time
import webbrowser
from collections.abc import Callable


def open_page(link: str) -> bool:
    """Open the broker's page in this computer's browser. False if that failed."""
    try:
        return webbrowser.open(link)
    except Exception:  # no browser available, e.g. a server; the user still has the link
        return False


def wait_until(connected: Callable[[], bool], seconds: float, *, every: float = 4) -> bool:
    """Check until signed in or out of time. Always checks at least once."""
    deadline = time.monotonic() + seconds
    while True:
        if connected():
            return True
        if time.monotonic() + every > deadline:
            return False
        time.sleep(every)
