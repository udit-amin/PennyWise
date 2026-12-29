"""The Claude plugin: self-contained, in sync with the package, right numbers."""
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
SKILL = ROOT / "plugin/skills/portfolio"


def run(tmp_path, holdings, *, ok=True):
    # Copied elsewhere and isolated (-I), so it can't lean on this repo or venv.
    skill = tmp_path / "skill"
    if not skill.exists():
        shutil.copytree(SKILL, skill)
    f = tmp_path / "h.json"
    f.write_text(json.dumps({"holdings": holdings}))
    r = subprocess.run(
        [sys.executable, "-I", skill / "scripts/analyse.py", f], capture_output=True, text=True
    )
    assert (r.returncode == 0) is ok, r.stderr
    return json.loads(r.stdout) if ok else r.stderr


def test_analytics_copy_matches_the_package():
    copy = SKILL / "scripts/pennywise/analytics"
    ours = {p.name: p.read_text() for p in (ROOT / "pennywise/analytics").glob("*.py")}
    assert {p.name: p.read_text() for p in copy.glob("*.py")} == ours, (
        "run: python connector/build.py"
    )


def test_merges_brokers_and_matches_isin_and_symbol(tmp_path):
    out = run(tmp_path, [
        {"isin": "INE009A01021", "quantity": "10", "avg_price": "1,400", "ltp": 1500, "broker": "Groww"},
        {"symbol": "infy-EQ", "quantity": 10, "avg_price": 1600, "ltp": 1500, "broker": "Kotak"},
        {"symbol": "HDFCBANK", "quantity": 10, "avg_price": 700, "ltp": 1000, "broker": "Groww"},
    ])
    assert out["check"]["distinct_stocks"] == 2
    assert out["check"]["total_invested"] == 37000
    assert out["check"]["total_value"] == 40000
    assert out["charts"]["holdings"][0] == {
        "symbol": "INFY", "sector": "Information Technology", "value": 30000,
        "weight_pct": 75, "invested": 30000, "pnl": 0, "pnl_pct": 0,
    }
    assert out["risk"]["market_cap_weights"] == {"large_cap": 1.0}
    assert {b["label"]: b["weight_pct"] for b in out["charts"]["by_broker"]} == {
        "groww": 62.5, "kotak": 37.5,
    }


def test_reports_what_it_could_not_place(tmp_path):
    rows = [{"symbol": "TINYCO", "quantity": 1, "ltp": 10}, {"symbol": "GOLDBEES", "quantity": 1}]
    check = run(tmp_path, rows)["check"]
    assert check["without_sector"] == ["TINYCO"]
    assert check["without_price"] == ["GOLDBEES"]
    rows[0]["sector"] = "Healthcare"
    assert run(tmp_path, rows)["check"]["without_sector"] == []


@pytest.mark.parametrize("bad", [
    {"symbol": "INFY", "quantity": "ten"}, {"symbol": "INFY", "quantity": 0}, {"quantity": 1},
])
def test_refuses_unreadable_rows(tmp_path, bad):
    assert "Holding 1" in run(tmp_path, [bad], ok=False)


def test_manifests_and_skill_header():
    plugin = json.loads((ROOT / "plugin/.claude-plugin/plugin.json").read_text())
    market = json.loads((ROOT / ".claude-plugin/marketplace.json").read_text())
    assert market["plugins"][0]["name"] == plugin["name"]
    assert (ROOT / market["plugins"][0]["source"] / ".claude-plugin/plugin.json").exists()
    for skill in (ROOT / "plugin/skills").iterdir():
        text = (skill / "SKILL.md").read_text()
        assert f"\nname: {skill.name}\n" in text
        assert len(re.search(r"^description: (.+)$", text, re.M)[1]) <= 1024


def test_guidance_names_only_tools_that_exist():
    """The skill and Project text must not drift from the extension's tools."""
    import asyncio

    from fastmcp import Client

    from pennywise.mcp.server import create_server

    async def names():
        async with Client(create_server()) as c:
            return {t.name for t in await c.list_tools()}, {p.name for p in await c.list_prompts()}

    tools, prompts = asyncio.run(names())
    assert prompts == {
        "portfolio_review", "am_i_diversified", "where_to_invest", "connect_my_broker",
    }
    ideas = ROOT / "plugin/skills/stock-ideas/SKILL.md"
    for path in (SKILL / "SKILL.md", ideas, ROOT / "PROJECT_INSTRUCTIONS.md"):
        named = set(re.findall(
            r"\b(?:(?:portfolio|groww|kotak)_[a-z_]+|(?:find|research)_stocks|review_holdings|tax_check|exclude_holdings|show_dashboard|save_plan|check_plan|update_plan_step|import_order_history)\b", path.read_text()
        )) - {"portfolio_shift"}  # a chart, not a tool
        assert named and named <= tools, path.name
