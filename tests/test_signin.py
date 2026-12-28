"""Signing in from a chat takes one action: approving on the broker's page."""
import asyncio

from fastmcp import Client

from pennywise import signin
from pennywise.connectors import kotak
from pennywise.connectors.registry import linked_brokers
from pennywise.mcp import broker_server


def _call(server, *calls):
    async def go():
        async with Client(server) as c:
            return [(await c.call_tool_mcp(n, a)) for n, a in calls]

    return asyncio.run(go())


def test_kotak_opens_the_page_and_notices_the_scan(monkeypatch):
    opened, checks = [], []
    monkeypatch.setattr("webbrowser.open", lambda link: opened.append(link) or True)
    monkeypatch.setattr(signin.time, "sleep", lambda s: None)

    def call(url, tool, args, *, label):
        if tool == "get_login":
            return {"url": "https://neo.kotaksecurities.com/q", "sessionid": "abc12345"}
        checks.append(tool)
        if checks.count("validate_login") < 3:
            return "Session authentication failed. Please login again."
        return {"message": "Success"}

    monkeypatch.setattr(kotak, "call_tool", call)
    server = broker_server.broker_server("kotak")
    ask, start, status = _call(
        server, ("connect", {}), ("connect", {"client_code": "ABCDE"}), ("status", {})
    )
    assert ask.isError and "client code" in ask.content[0].text
    assert opened == ["https://neo.kotaksecurities.com/q"]
    assert start.structuredContent["page_opened_on_computer"] is True
    assert status.structuredContent == {"connected": True}
    assert linked_brokers() == ["kotak"]


def test_status_does_not_wait_when_nothing_is_in_progress(monkeypatch):
    def never(*a, **k):
        raise AssertionError("should not wait")

    monkeypatch.setattr(broker_server, "wait_until", never)
    for name in ("groww", "kotak"):
        assert _call(broker_server.broker_server(name), ("status", {}))[0].structuredContent[
            "connected"] is False


def test_waiting_gives_up_on_time(monkeypatch):
    clock = [0.0]
    monkeypatch.setattr(signin.time, "monotonic", lambda: clock[0])
    monkeypatch.setattr(signin.time, "sleep", lambda s: clock.__setitem__(0, clock[0] + s))
    assert not signin.wait_until(lambda: False, 45)
    assert clock[0] <= 45


def test_a_missing_browser_is_not_an_error(monkeypatch):
    def fail(link):
        raise RuntimeError

    monkeypatch.setattr("webbrowser.open", fail)
    assert signin.open_page("https://x") is False


def test_a_working_groww_login_is_reused(monkeypatch):
    import time

    from pennywise import credentials
    from pennywise.connectors import groww_account

    def never():
        raise AssertionError("must not use up another Groww login")

    monkeypatch.setattr(groww_account, "start", never)
    credentials.set_account_session(
        "groww", {"access_token": "t", "expires_at": time.time() + 3600}
    )
    reply = _call(broker_server.broker_server("groww"), ("connect", {}))[0].structuredContent
    assert reply["status"] == "already_connected" and reply["connected"] is True
