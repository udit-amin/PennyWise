from pennywise.analytics.charts import chart_data
from pennywise.analytics.risk import analyze_portfolio
from pennywise.cards import comparison_card, portfolio_card, rupees


def test_rupees_use_indian_grouping():
    assert [rupees(v) for v in (0, 999, 30000, 1234567, -45678, 12345678)] == [
        "₹0", "₹999", "₹30,000", "₹12,34,567", "-₹45,678", "₹1,23,45,678",
    ]


def _tables_are_well_formed(card):
    block = []
    for line in [*card.splitlines(), ""]:
        if line.startswith("|"):
            block.append(line.count("|"))
        else:
            assert len(set(block)) <= 1, card
            block = []


def test_portfolio_card():
    holdings = [
        {"symbol": "UP", "quantity": 10, "avg_price": 50, "ltp": 100, "market_cap_bucket": "mid_cap"},
        {"symbol": "DOWN", "quantity": 1, "avg_price": 200, "ltp": 100, "market_cap_bucket": "large_cap"},
    ]
    card = portfolio_card(chart_data(holdings, analyze_portfolio(holdings)))
    _tables_are_well_formed(card)
    assert "Your portfolio: ₹1,100" in card
    assert "UP ₹500 (+100%)" in card and "DOWN -₹100 (-50%)" in card and "Mid-size 91%" in card
    assert not set("█░▓▒") & set(card)  # tables only; charts are drawn, not typed


def test_comparison_card_copes_with_missing_figures():
    stock = {
        "symbol": "X", "sector": "Energy", "score": {"total": None}, "red_flags": ["flag one"],
        "price_as_of": None, "fails_health_checks": ["no current profit"], "portfolio_fit": None,
        "fundamentals": {"pe": None, "return_on_equity_pct": None, "profit_growth_yoy_pct": None},
        "analysts": {"count": 0, "target_vs_price_pct": None}, "trend": {},
    }
    card = comparison_card([stock], 30000)
    _tables_are_well_formed(card)
    assert "Fails 1" in card and "no current profit; flag one" in card
    assert comparison_card([], None) == ""


def test_comparison_card_carries_price_history_for_a_line_chart():
    from pennywise.cards import _trend_table

    weeks = [{"week": f"w{i}", "NIFTY 50": 100 + i, "X": 100 - i} for i in range(52)]
    rows = [r for r in _trend_table(weeks, ["X", "MISSING"]) if r.startswith("| w")]
    assert rows[0] == "| w0 | 100 | 100 |" and rows[-1] == "| w51 | 151 | 49 |"
    assert 12 <= len(rows) <= 15
    assert _trend_table([], ["X"]) == []
