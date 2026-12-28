"""Holdings the user has said to leave out, such as ones held for a relative.

Remembered between chats and applied when the portfolio is built, so every total,
percentage, review and plan agrees. The broker's own holdings list still shows them.
"""
from __future__ import annotations

from pennywise import credentials as creds_mod


def excluded() -> list[str]:
    return list(creds_mod.load().get("excluded_holdings") or [])


def keep(holdings: list[dict]) -> list[dict]:
    out = set(excluded())
    return [h for h in holdings if h.get("symbol") not in out]


def matching(names: list[str], known: list[str]) -> tuple[list[str], list[str]]:
    """Holdings each name refers to, and the names that match nothing.

    An exact name wins; otherwise any holding containing the words, so "gilt"
    finds "ABC Gilt Fund".
    """
    found: list[str] = []
    unknown = []
    for name in names:
        wanted = name.strip().lower()
        hits = [k for k in known if k.lower() == wanted] or [
            k for k in known if wanted and all(w in k.lower() for w in wanted.split())
        ]
        if not hits:
            unknown.append(name)
        found += [h for h in hits if h not in found]
    return found, unknown


def change(symbols: list[str], *, exclude: bool) -> None:
    now = [s for s in excluded() if s not in symbols] + (symbols if exclude else [])
    creds_mod.update(excluded_holdings=now)
    creds_mod.mark_sources_changed()
