"""The user's plan, and what they have actually bought and sold.

Brokers are the source of truth: a step counts as done only when the broker shows
the trade, never because someone said so. Neither broker's login gives past trades,
only today's, so each check writes down what it sees. Over time that becomes the
trade history the logins don't provide.

Kept in PennyWise's private file. Nothing here can place an order.
"""
from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone

from pennywise import credentials as creds_mod
from pennywise.connectors.broker import BrokerError

INDIA = timezone(timedelta(hours=5.5))
_TINY = 1e-6


def india_now() -> datetime:
    return datetime.now(INDIA)


def market_open(now: datetime) -> bool:
    """NSE trading hours. Doesn't know holidays, which only means a fresher fetch."""
    return now.weekday() < 5 and time(9, 15) <= now.time() <= time(15, 45)


# ── storage ───────────────────────────────────────────────────────────


def _load() -> dict:
    return creds_mod.load().get("tracker") or {"steps": [], "log": [], "seen": {}}


def _save(state: dict) -> None:
    creds_mod.update(tracker=state)


def logged_trades() -> list[dict]:
    """Trades seen at the brokers, in the form the tax check uses."""
    return [{**t, "date": date.fromisoformat(t["date"])} for t in _load()["log"]]


# ── the plan ──────────────────────────────────────────────────────────


def save_plan(steps: list[dict], today: date) -> list[dict]:
    """Replace what is still to do. Finished steps stay as a record."""
    state = _load()
    progress = _progress(state)
    kept = [
        {**s, "quantity": progress[s["id"]], "status": "done"} if 0 < progress[s["id"]] < s["quantity"]
        else s
        for s in state["steps"]
        if progress[s["id"]] > 0
    ]
    next_id = max((s["id"] for s in state["steps"]), default=0) + 1
    # Trades already logged today belong to the new plan only if nothing older claims them.
    new = [
        {"id": next_id + i, "status": "planned", "created": today.isoformat(), **s}
        for i, s in enumerate(steps)
    ]
    state["steps"] = kept + new
    _save(state)
    return new


def set_status(step_id: int, status: str, note: str | None) -> dict:
    state = _load()
    for s in state["steps"]:
        if s["id"] == step_id:
            s["status"] = status
            if note:
                s["note"] = note
            _save(state)
            return s
    raise BrokerError(f"There is no step {step_id} in the plan.")


def _progress(state: dict) -> dict[int, float]:
    """Quantity filled per step. Trades fill steps for that share in plan order,
    so buying 6 against "5 now, 4 later" finishes the first and starts the second."""
    left = [
        {"symbol": t["symbol"], "side": t["side"], "date": t["date"], "quantity": t["quantity"]}
        for t in sorted(state["log"], key=lambda t: t["date"])
    ]
    filled = {}
    for s in state["steps"]:
        done = 0.0
        if s["status"] != "skipped":
            for t in left:
                if (t["symbol"], t["side"]) == (s["symbol"], s["side"]) and t["date"] >= s["created"]:
                    take = min(t["quantity"], s["quantity"] - done)
                    t["quantity"] -= take
                    done += take
        filled[s["id"]] = done
    return filled


# ── checking against the brokers ──────────────────────────────────────


def record(broker: str, trades: list[dict], today: date) -> None:
    """Write down today's trades at one broker, replacing an earlier look today."""
    state = _load()
    day = today.isoformat()
    state["log"] = [t for t in state["log"] if (t["broker"], t["date"]) != (broker, day)]
    state["log"] += [{
        "broker": broker, "date": day, "symbol": t["symbol"], "isin": t.get("isin") or t["symbol"],
        "side": t["side"], "quantity": t["quantity"], "value": t["quantity"] * t["price"],
    } for t in trades]
    _save(state)


def compare_holdings(holdings: list[dict], today: date, scope: list[str]) -> list[dict]:
    """Quantity changes since the last check that no recorded trade explains.

    ``scope`` names what the holdings cover (linked brokers, left-out holdings). When
    that changes, quantities change for that reason, so this check only starts afresh.
    """
    state = _load()
    now = {h["symbol"]: float(h["quantity"]) for h in holdings}
    before = state["seen"].get("quantities") if state["seen"].get("scope") == scope else None
    since = state["seen"].get("date")
    surprises = []
    if before is not None:
        for symbol in sorted(now.keys() | before.keys()):
            change = now.get(symbol, 0.0) - before.get(symbol, 0.0)
            if abs(change) <= _TINY:
                continue
            known = {
                sum(t["quantity"] * (1 if t["side"] == "BUY" else -1) for t in state["log"]
                    if t["symbol"] == symbol and t["date"] >= start)
                for start in (since, today.isoformat())
            }
            if not any(abs(change - k) <= 0.01 for k in known):
                surprises.append({"symbol": symbol, "was": before.get(symbol, 0.0),
                                  "now": now.get(symbol, 0.0)})
    state["seen"] = {"date": today.isoformat(), "quantities": now, "scope": scope}
    _save(state)
    return surprises


def report(today: date) -> dict:
    """Each step with its real progress, what is due, and trades nobody planned."""
    state = _load()
    filled = _progress(state)
    steps = []
    for s in state["steps"]:
        done = filled[s["id"]]
        status = s["status"]
        if status != "skipped":
            status = "done" if done >= s["quantity"] - _TINY else "part done" if done else "to do"
        row = {**s, "status": status, "filled": done, "left": max(0.0, s["quantity"] - done)}
        if status in ("to do", "part done"):
            starts, ends = s.get("not_before"), s.get("by")
            row["timing"] = (
                "overdue" if ends and ends < today.isoformat()
                else "waiting" if starts and starts > today.isoformat() else "now"
            )
        steps.append(row)
    planned: dict[tuple, float] = {}
    for s in steps:
        key = (s["symbol"], s["side"])
        planned[key] = planned.get(key, 0.0) + s["filled"]
    unplanned = []
    for t in state["log"]:
        key = (t["symbol"], t["side"])
        extra = t["quantity"] - planned.get(key, 0.0)
        planned[key] = max(0.0, planned.get(key, 0.0) - t["quantity"])
        if extra > _TINY:
            unplanned.append({"date": t["date"], "symbol": t["symbol"], "side": t["side"],
                              "quantity": extra, "price": round(t["value"] / t["quantity"], 2)})
    return {
        "steps": steps,
        "trades_today": [
            {"broker": t["broker"], "symbol": t["symbol"], "side": t["side"],
             "quantity": t["quantity"], "price": round(t["value"] / t["quantity"], 2)}
            for t in state["log"] if t["date"] == today.isoformat()
        ],
        "trades_outside_the_plan": unplanned,
    }
