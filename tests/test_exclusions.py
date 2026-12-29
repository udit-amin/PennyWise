import asyncio

from fastmcp import Client

from pennywise import exclusions, tagging
from pennywise.mcp.server import create_server


class Broker:
    has_positions = True

    def __enter__(self):
        return self

    def __exit__(self, *a):
        pass

    def holdings_with_ltp(self):
        return [
            {"symbol": "INFY", "quantity": 1, "avg_price": 50, "ltp": 100, "ltp_source": "x"},
            {"symbol": "ABC Gilt Fund", "quantity": 1, "avg_price": 50, "ltp": 200,
             "ltp_source": "x", "asset_class": "mutual_fund"},
            {"symbol": "XYZ Gilt Fund", "quantity": 1, "avg_price": 50, "ltp": 200,
             "ltp_source": "x", "asset_class": "mutual_fund"},
        ]

    def positions(self):
        return []

    def todays_trades(self):
        return []


def test_leaving_out_and_bringing_back(monkeypatch):
    monkeypatch.setattr(tagging, "require_linked_brokers", lambda: ["kotak"])
    monkeypatch.setattr(tagging, "open_broker", lambda name: Broker())

    async def go():
        async with Client(create_server()) as c:
            async def call(name, args=None):
                r = await c.call_tool_mcp(name, args or {})
                return r.content[0].text if r.isError else r.structuredContent

            assert (await call("portfolio_charts"))["total_value"] == 500
            done = await call("exclude_holdings", {"names": ["gilt"]})
            assert done["left_out_now"] == ["ABC Gilt Fund", "XYZ Gilt Fund"]
            after = await call("portfolio_charts")
            assert after["total_value"] == 100 and after["holdings"][0]["weight_pct"] == 100
            assert "Left out at your request: ABC Gilt Fund" in after["card"]
            assert "matches: silver" in await call("exclude_holdings", {"names": ["silver"]})
            back = await call("exclude_holdings", {"names": ["abc gilt"], "exclude": False})
            assert back["all_left_out"] == ["XYZ Gilt Fund"]
            assert (await call("portfolio_charts"))["total_value"] == 300

    asyncio.run(go())


def test_an_exact_name_does_not_catch_similar_ones():
    assert exclusions.matching(["itc"], ["ITC", "ITCHOTELS"]) == (["ITC"], [])
    assert exclusions.matching(["nothing", ""], ["ITC"]) == ([], ["nothing", ""])
