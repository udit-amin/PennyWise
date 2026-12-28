"""Stock screen and research, with Yahoo and Screener faked."""
import time

import pytest

from pennywise import research
from pennywise.agents.risk_analyzer import risk_analyzer_node
from pennywise.connectors.screener import Fundamentals, ScreenerScraper


def info(**over):
    base = {
        "longName": "Good Co", "currentPrice": 100.0, "trailingPE": 20.0, "forwardPE": 16.0,
        "returnOnEquity": 0.22, "profitMargins": 0.15, "earningsGrowth": 0.2,
        "revenueGrowth": 0.15, "debtToEquity": 20.0, "freeCashflow": 1e9,
        "recommendationMean": 1.8, "numberOfAnalystOpinions": 20, "targetMeanPrice": 115.0,
        "twoHundredDayAverage": 95.0, "fiftyDayAverage": 98.0, "fiftyTwoWeekHigh": 110.0,
    }
    return base | over


# PI Industries as it stood in December 2026: far down, and for a reason.
FALLEN = info(
    longName="Fallen Co", currentPrice=1291.2, trailingPE=22.3, forwardPE=12.2,
    returnOnEquity=0.079, earningsGrowth=-0.702, revenueGrowth=-0.091, debtToEquity=2.6,
    freeCashflow=-2e9, recommendationMean=3.125, numberOfAnalystOpinions=24,
    targetMeanPrice=1982.7, twoHundredDayAverage=2434.7, fiftyDayAverage=1900.0,
    fiftyTwoWeekHigh=3400.0,
)


def facts(symbol="INFY", **over):
    return research._facts(symbol, info(**over), research.nse500().get(symbol))


@pytest.fixture
def market(monkeypatch):
    listings = research.nse500()
    data = {s: info() for s in list(listings)[:60]}
    monkeypatch.setattr(research, "_healthy_symbols", lambda: set(data))
    monkeypatch.setattr(research, "_info", lambda s: data.get(s))
    monkeypatch.setattr(research, "_price_history", lambda symbols: ({}, []))
    record = Fundamentals("X", 20.0, 3.0, 0.2, 20.0, 1.0, None, None, None, 12.0, 15.0, ["x"])
    monkeypatch.setattr(ScreenerScraper, "fetch", lambda self, t: record)
    return data


def test_a_fallen_stock_with_shrinking_profit_is_never_shortlisted(market):
    victim = next(iter(market))
    market[victim] = FALLEN
    found = research.find_stocks([], count=10)
    assert victim not in {f["symbol"] for f in found["stocks"]}
    dropped = found["how_it_was_chosen"]["why_others_were_dropped"]
    assert dropped["latest quarterly profit down more than 20%"] == 1


def test_research_says_why_a_stock_fails_and_ranks_it_last(market):
    good, bad = list(market)[:2]
    market[bad] = FALLEN
    result = research.research_stocks([bad, good], [])
    assert [f["symbol"] for f in result["stocks"]] == [good, bad]
    assert len(result["stocks"][1]["fails_health_checks"]) == 4
    assert result["charts"]["score_breakdown"][0]["symbol"] == good


def test_size_of_a_fall_does_not_change_the_score():
    a, b = facts(fiftyTwoWeekHigh=105.0), facts(fiftyTwoWeekHigh=400.0)
    assert research.score(a, 18) == research.score(b, 18)
    assert any("year high" in flag for flag in research.red_flags(b))


def test_shortlist_skips_what_is_owned_and_spreads_sectors(market):
    owned = next(iter(market))
    holdings = [{"symbol": owned, "quantity": 10, "ltp": 100.0}]
    stocks = research.find_stocks(holdings, amount=1000, count=6)["stocks"]
    assert owned not in {f["symbol"] for f in stocks}
    sectors = [f["sector"] for f in stocks]
    assert max(sectors.count(s) for s in sectors) <= 2
    assert stocks[0]["portfolio_fit"]["shares_for_amount"] == 10


def test_missing_data_lowers_coverage_instead_of_counting_as_good():
    full = research.score(facts(), 18)
    thin = research.score(facts(returnOnEquity=None, forwardPE=None, earningsGrowth=None), 18)
    assert full["data_coverage_pct"] == 100 and thin["data_coverage_pct"] < 70


def test_lenders_are_not_judged_on_debt():
    f = facts("HDFCBANK", debtToEquity=900.0)
    assert f["fundamentals"]["debt_to_equity"] is None
    assert not any("debt" in r for r in research.disqualified(f) + research.red_flags(f))
    assert research.score(f, 18)["data_coverage_pct"] == 100


def test_flags_disagreeing_sources_and_weak_long_term_growth(market, monkeypatch):
    record = Fundamentals("X", 30.0, 3.0, 0.2, 20.0, 1.0, None, None, None, 12.0, 2.0)
    monkeypatch.setattr(ScreenerScraper, "fetch", lambda self, t: record)
    flags = " ".join(research.research_stocks([next(iter(market))], [])["stocks"][0]["red_flags"])
    assert "sources disagree" in flags and "2% a year" in flags


def test_old_results_date_is_not_shown_as_upcoming():
    assert facts(earningsTimestampStart=time.time() - 86400)["next_results"] is None


def test_too_little_data_is_an_error_not_a_ranking(market, monkeypatch):
    monkeypatch.setattr(research, "_info", lambda s: None)
    with pytest.raises(research.ResearchError, match="too few"):
        research.find_stocks([])


def test_portfolio_view_and_research_agree_on_size_and_sector(market):
    """Two different size rules once gave two answers for the same portfolio."""
    # Meesho is above the old rupee cut-off for "large", but NSE says mid-size.
    holdings = [
        {"symbol": "MEESHO", "quantity": 1, "ltp": 300.0, "avg_price": 1.0},
        {"symbol": "INFY", "quantity": 1, "ltp": 700.0, "avg_price": 1.0},
        {"symbol": "NIFTYBEES", "quantity": 1, "ltp": 500.0, "avg_price": 1.0},
    ]
    tagged = {"MEESHO": {"industry": "?", "market_cap_cr": 124359.0}}
    risk = risk_analyzer_node({"holdings": [dict(h) for h in holdings], "fundamentals": tagged})
    view = risk["risk_metrics"]
    assert view["market_cap_weights"]["mid_cap"] == pytest.approx(0.3)

    mid = facts("ASHOKLEY")
    fit = research._fit(mid, holdings, None)
    assert fit["size_now_pct"] == 100 * round(view["market_cap_weights"]["mid_cap"], 3)
    it = research._fit(facts("TCS"), holdings, None)
    assert it["sector_now_pct"] == pytest.approx(
        100 * view["sector_weights"]["Information Technology"], abs=0.1
    )


def test_buying_moves_the_mix_the_right_way():
    holdings = [{"symbol": "INFY", "quantity": 10, "ltp": 100.0, "avg_price": 1.0}]
    fit = research._fit(facts("ASHOKLEY"), holdings, 1000)
    assert (fit["shares_for_amount"], fit["size_now_pct"], fit["size_after_pct"]) == (10, 0.0, 50.0)


def test_review_judges_the_company_not_the_loss(market):
    from pennywise.cards import review_card

    good, bad, new = list(market)[:3]
    market[bad] = FALLEN
    market[new] = info(numberOfAnalystOpinions=0)
    holdings = [
        {"symbol": good, "quantity": 1, "ltp": 100.0, "avg_price": 400.0},   # down 75%
        {"symbol": bad, "quantity": 1, "ltp": 100.0, "avg_price": 50.0},     # up 100%
        {"symbol": new, "quantity": 1, "ltp": 100.0, "avg_price": 200.0},
        {"symbol": "A FUND", "quantity": 1, "ltp": 100.0, "asset_class": "mutual_fund"},
    ]
    review = research.review_holdings(holdings)
    verdicts = {r["symbol"]: r["verdict"] for r in review["stocks"]}
    assert verdicts == {good: "holds up", bad: "look closely", new: "not enough data"}
    assert review["not_reviewed"] == [{"symbol": "A FUND", "kind": "mutual_fund"}]
    card = review_card(review)
    assert "3 shares checked" in card and f"| {good} |" not in card


def test_gaps_in_yahoo_are_filled_before_judging(market, monkeypatch):
    symbol, loser = list(market)[:2]
    market[symbol] = info(returnOnEquity=None, trailingPE=146.0)
    market[loser] = info(trailingPE=None, returnOnEquity=-0.36)
    record = Fundamentals("X", 41.4, 3.0, 0.2, 16.4, 1.0, None, None, None, 12.0, 25.0)
    monkeypatch.setattr(ScreenerScraper, "fetch", lambda self, t: record)
    rows = {r["symbol"]: r for r in research.review_holdings(
        [{"symbol": s, "quantity": 1, "ltp": 100.0, "avg_price": 90.0} for s in (symbol, loser)]
    )["stocks"]}
    assert rows[symbol]["verdict"] == "holds up"
    assert rows[loser]["verdict"] == "look closely" and "no current profit" in rows[loser]["reasons"]
    assert research.research_stocks([symbol], [])["stocks"][0]["fundamentals"]["pe"] == 41.4


def test_one_mild_sign_is_watch_not_alarm(market):
    symbol = next(iter(market))
    market[symbol] = info(returnOnEquity=0.09)
    row = research.review_holdings([{"symbol": symbol, "quantity": 1, "ltp": 100.0}])["stocks"][0]
    assert (row["verdict"], row["reasons"]) == ("watch", [research.LOW_RETURN])
