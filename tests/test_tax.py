from datetime import date

import pytest

from pennywise import credentials, trades
from pennywise.analytics.tax import equity_tax, long_term_from, match_trades, tax_report
from pennywise.cards import tax_card
from pennywise.connectors.broker import BrokerError

TODAY = date(2026, 12, 29)


def t(side, quantity, price, day, symbol="ABC", isin="INE0"):
    return {"symbol": symbol, "isin": isin, "side": side, "quantity": float(quantity),
            "value": float(quantity * price), "date": day}


def h(quantity, price, symbol="ABC", isin="INE0"):
    return {"symbol": symbol, "isin": isin, "quantity": quantity, "ltp": price}


def test_long_term_starts_the_day_after_a_full_year():
    assert long_term_from(date(2025, 3, 10)) == date(2026, 3, 11)
    assert long_term_from(date(2024, 2, 29)) == date(2025, 3, 1)


@pytest.mark.parametrize("short,long,tax", [
    (10_000, 0, 2_080),            # 20% plus cess
    (0, 125_000, 0),               # within the allowance
    (0, 225_000, 13_000),          # 12.5% of the extra 1 lakh, plus cess
    (-50_000, 225_000, 6_500),     # a short-term loss reduces long-term gains
    (10_000, -50_000, 2_080),      # a long-term loss can't reduce short-term gains
    (-10_000, -10_000, 0),
])
def test_equity_tax(short, long, tax):
    assert equity_tax(short, long) == pytest.approx(tax)


def test_oldest_shares_are_sold_first():
    lots, sales, _ = match_trades([
        t("BUY", 10, 100, date(2024, 1, 1)), t("BUY", 10, 200, date(2026, 6, 1)),
        t("SELL", 15, 300, date(2026, 7, 1)),
    ])
    assert [(s["gain"], s["long_term"]) for s in sales] == [(2000, True), (500, False)]
    assert [(lot["quantity"], lot["price"]) for lot in lots["INE0"]] == [(5, 200)]


def test_same_day_round_trips_are_not_capital_gains():
    lots, sales, unmatched = match_trades([
        t("BUY", 10, 100, TODAY), t("SELL", 10, 110, TODAY),
    ])
    assert not sales and not unmatched and not lots["INE0"]


def test_sale_splits_gains_and_waiting_saves_tax():
    history = [t("BUY", 10, 1000, date(2025, 1, 1)), t("BUY", 10, 1000, date(2026, 2, 1))]
    report = tax_report(history, [h(20, 2000)], TODAY, {"ABC": 15})
    assert report["this_sale"] == {
        "short_term_gain": 5000, "long_term_gain": 10000, "extra_tax": 1040, "not_included": [],
    }
    row = report["holdings"][0]
    assert (row["short_term_quantity"], row["tax_if_all_sold_now"]) == (10, 2080)
    assert row["all_gains_long_term_from"] == "2027-02-02"
    assert report["opportunities"]["worth_waiting"][0]["tax_saved"] == 2080
    assert "₹1,040" in tax_card(report)


def test_earlier_sales_use_up_the_allowance():
    history = [
        t("BUY", 100, 1000, date(2024, 1, 1)), t("SELL", 50, 3500, date(2026, 5, 1)),
    ]
    report = tax_report(history, [h(50, 3000)], TODAY)
    assert report["sold_this_year"]["tax_free_long_term_allowance_left"] == 0
    assert report["holdings"][0]["tax_if_all_sold_now"] == 13000
    last_year = [history[0], history[1] | {"date": date(2026, 3, 31)}]
    report = tax_report(last_year, [h(50, 3000)], TODAY)
    assert report["sold_this_year"]["tax_free_long_term_allowance_left"] == 125000


def test_no_figure_when_trades_do_not_explain_the_holding():
    # A 1:1 bonus: 10 bought, 20 held.
    report = tax_report([t("BUY", 10, 100, date(2025, 1, 1))], [h(20, 90)], TODAY, {"ABC": 5})
    assert report["holdings"] == [] and report["could_not_work_out"][0]["symbol"] == "ABC"
    assert report["this_sale"]["not_included"] == ["ABC"]
    assert "needs checking: ABC" in tax_card(report)


def test_warns_when_the_report_starts_after_the_first_purchases():
    history = [
        t("SELL", 5, 900, date(2026, 5, 1), symbol="OLD", isin="INE1"),
        t("SELL", 5, 900, date(2025, 5, 1), symbol="OLDER", isin="INE2"),
        t("BUY", 10, 100, date(2026, 7, 1)),
    ]
    report = tax_report(history, [h(10, 90)], TODAY, {"ABC": 10})
    gap = report["history_gap"]
    assert (gap["companies_sold_without_a_purchase"], gap["of_which_sold_this_year"]) == (2, 1)
    assert report["sold_this_year"]["complete"] is False
    assert report["this_sale"]["short_term_gain"] == -100  # still worked out
    assert "incomplete" in tax_card(report)
    assert "history_gap" not in tax_report(history[2:], [h(10, 90)], TODAY)


def test_gold_funds_get_no_allowance():
    gold = dict(symbol="GOLDBEES", isin="INF0")
    report = tax_report([t("BUY", 10, 100, date(2025, 1, 1), **gold)], [h(10, 200, **gold)], TODAY)
    assert report["holdings"][0]["tax_if_all_sold_now"] == 130
    assert report["opportunities"]["long_term_gains_available"] == []


REPORT = """Name,Private Person
Unique Client Code,9999999999

Order history for stocks

Stock name,Symbol,ISIN,Type,Quantity,Value,Exchange,Exchange Order Id,Execution date and time,Order status
ABC Ltd,ABC,INE0,BUY,10,"1,000.50",NSE,1,05-02-2025 10:15 AM,Executed
ABC Ltd,ABC,INE0,SELL,4,500,BSE,2,17-03-2026 02:30 PM,Executed
ABC Ltd,ABC,INE0,BUY,99,1,NSE,3,17-03-2026 02:31 PM,Cancelled
"""


def test_reads_the_report_and_keeps_only_trades():
    found = trades.read_order_history_text(REPORT)
    assert [(x["side"], x["quantity"], x["value"], x["date"]) for x in found] == [
        ("BUY", 10, 1000.5, date(2025, 2, 5)), ("SELL", 4, 500, date(2026, 3, 17)),
    ]
    trades.save(found)
    assert trades.load() == found
    stored = credentials.credentials_path().read_text()
    assert "Private Person" not in stored and "9999999999" not in stored


def test_reads_an_excel_report(tmp_path):
    import csv
    import io

    import openpyxl

    book = openpyxl.Workbook()
    for row in csv.reader(io.StringIO(REPORT)):
        book.active.append(row)
    path = tmp_path / "report.xlsx"
    book.save(path)
    assert trades.read_order_history_file(path) == trades.read_order_history_text(REPORT)


@pytest.mark.parametrize("text,message", [
    ("a,b\n1,2", "no trade list"),
    (REPORT.replace("05-02-2025 10:15 AM", "sometime"), "date"),
    (REPORT.replace("BUY,10,", "BUY,ten,"), "amount"),
])
def test_refuses_a_report_it_cannot_read_exactly(text, message):
    with pytest.raises(BrokerError, match=message):
        trades.read_order_history_text(text)


def test_only_opens_spreadsheets(tmp_path):
    secret = tmp_path / "secret.txt"
    secret.write_text("x")
    with pytest.raises(BrokerError, match="isn't an order history"):
        trades.read_order_history_file(secret)
