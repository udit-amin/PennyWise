import httpx
import pytest

from pennywise.connectors.screener import ScreenerScraper, clear_cache


@pytest.fixture(autouse=True)
def _clean_cache():
    clear_cache()
    yield
    clear_cache()

SAMPLE_HTML = """
<html><body>
<ul id="top-ratios">
  <li class="flex flex-space-between" data-source="default">
    <span class="name">Market Cap</span>
    <span class="nowrap value">₹ <span class="number">12,345</span> Cr.</span>
  </li>
  <li><span class="name">Stock P/E</span><span class="value"><span class="number">28.4</span></span></li>
  <li><span class="name">Price to book value</span><span class="value"><span class="number">3.10</span></span></li>
  <li><span class="name">Debt to equity</span><span class="value"><span class="number">0.45</span></span></li>
  <li><span class="name">ROE</span><span class="value"><span class="number">18.2</span> %</span></li>
</ul>
<a href="/market/IN03/" title="Broad Sector">Energy</a>
<a href="/market/IN03/IN0301/" title="Sector">Oil, Gas &amp; Consumable Fuels</a>
<a href="/market/IN03/IN0301/IN030103/" title="Broad Industry">Petroleum Products</a>
<a href="/market/IN03/IN0301/IN030103/IN030103001/" title="Industry">Refineries &amp; Marketing</a>
</body></html>
"""


def test_screener_parses_top_ratios():
    f = ScreenerScraper._parse("ACME", SAMPLE_HTML)
    assert f.ticker == "ACME"
    assert f.market_cap_cr == 12345.0
    assert f.pe == 28.4
    assert f.pb == 3.10
    assert f.debt_to_equity == 0.45
    assert f.roe == 18.2


def test_screener_extracts_full_sector_hierarchy():
    f = ScreenerScraper._parse("ACME", SAMPLE_HTML)
    assert f.broad_sector == "Energy"
    assert f.sector == "Oil, Gas & Consumable Fuels"
    assert f.industry == "Refineries & Marketing"


def test_screener_handles_missing_ratios():
    f = ScreenerScraper._parse("X", "<html><body></body></html>")
    assert f.pe is None and f.roe is None
    assert f.industry is None and f.broad_sector is None and f.sector is None


def test_uses_group_accounts_and_works_out_debt(monkeypatch):
    from pennywise.connectors import screener

    def page(pe):
        return f"""<ul id="top-ratios">
          <li><span class="name">Stock P/E</span><span class="number">{pe}</span></li>
          <li><span class="name">Current Price</span><span class="number">2,263</span></li>
          <li><span class="name">Book Value</span><span class="number">565</span></li></ul>
        <section id="balance-sheet"><table><tbody>
          <tr><td>Equity Capital</td><td>190</td><td>191</td></tr>
          <tr><td>Reserves</td><td>10,000</td><td>10,607</td></tr>
          <tr><td>Borrowings\xa0+</td><td>2,620</td><td>3,194</td></tr></tbody></table></section>
        <section id="profit-loss"><table><thead><tr><th></th><th>Mar 2025</th><th>Mar 2026</th>
          <th>TTM</th></tr></thead><tbody><tr><td>Sales\xa0+</td><td>9</td><td>9</td><td>9</td></tr>
          <tr><td>Net Profit\xa0+</td><td>1,702</td><td>1,896</td><td>2,002</td></tr></tbody></table></section>
        <table class="ranges-table"><tr><th>Compounded Profit Growth</th></tr>
          <tr><td>3 Years:</td><td>7%</td></tr></table>"""

    def get(self, url):
        text = page("21.3") if url.endswith("/consolidated/") else page("25.3")
        return httpx.Response(200, text=text, request=httpx.Request("GET", url))

    screener.clear_cache()
    monkeypatch.setattr(screener.ScreenerScraper, "_get", get)
    with screener.ScreenerScraper() as s:
        f = s.fetch("MPHASIS")
    screener.clear_cache()
    assert (f.pe, f.pb, f.debt_to_equity, f.profit_growth_3y) == (21.3, 4.01, 0.3, 7.0)
    assert f.yearly_profit == {"2025": 1702.0, "2026": 1896.0}
