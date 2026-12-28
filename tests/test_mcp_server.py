import asyncio

from fastmcp import Client

from pennywise.mcp.server import create_server

SHARED = {"status", "disconnect", "holdings", "positions", "prices"}
BROKER_TOOLS = {"groww": SHARED | {"connect", "import_holdings"}, "kotak": SHARED | {"connect"}}


def _tools(server):
    async def go():
        async with Client(server) as c:
            return {t.name: t for t in await c.list_tools()}

    return asyncio.run(go())


def test_brokers_share_their_data_tools_and_nothing_trades():
    tools = _tools(create_server())
    for broker, expected in BROKER_TOOLS.items():
        assert {n.removeprefix(f"{broker}_") for n in tools if n.startswith(broker)} == expected
        assert set(_tools(create_server(broker))) == expected
    assert not [n for n in tools if any(w in n for w in ("order", "buy", "sell", "trade")) and n != "import_order_history"]
    assert all(t.annotations.readOnlyHint is not None for t in tools.values())


def test_unlinked_broker_tells_the_assistant_what_to_do():
    async def go():
        async with Client(create_server()) as c:
            return await c.call_tool_mcp("kotak_holdings", {})

    result = asyncio.run(go())
    assert result.isError and "connect" in result.content[0].text
