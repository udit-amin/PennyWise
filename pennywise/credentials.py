"""What PennyWise remembers about linked brokers, in ``~/.pennywise``.

One owner-only JSON file holding the Kotak Neo session and the most recently
imported Groww holdings. No passwords, PINs or API keys are stored.
"""
from __future__ import annotations

import json
import os
import stat
import time
from pathlib import Path
from typing import Any


def credentials_path() -> Path:
    return Path.home() / ".pennywise" / "credentials.json"


def load() -> dict:
    p = credentials_path()
    if not p.exists():
        return {}
    try:
        return json.loads(p.read_text())
    except (OSError, json.JSONDecodeError):
        return {}


def save(data: dict) -> None:
    write_private(credentials_path(), json.dumps(data, indent=2, default=str))


def write_private(p: Path, text: str) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    # Owner-only from the first byte: a chmod after the write would leave a
    # window in which other local users could read the file.
    tmp.unlink(missing_ok=True)
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, stat.S_IRUSR | stat.S_IWUSR)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(text)
    tmp.replace(p)


def update(**fields: Any) -> None:
    data = load()
    data.update(fields)
    save(data)


def get_account_session(broker: str) -> dict:
    """What we hold for a broker's hosted sign-in; {} when never connected."""
    return load().get(f"{broker}_account") or {}


def set_account_session(broker: str, session: dict) -> None:
    update(**{f"{broker}_account": session})


def mark_sources_changed() -> None:
    """Note that the linked accounts changed, so cached snapshots are outdated."""
    update(sources_changed_at=int(time.time()))
