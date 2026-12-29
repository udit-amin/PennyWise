"""Refresh the bundled stock list from NSE's published index constituents.

    python connector/update_nse500.py

Nifty 100, Midcap 150 and Smallcap 250 together make up the Nifty 500, and
line up with SEBI's large/mid/small-cap definitions. NSE rebalances them every
March and September. Run connector/build.py afterwards.
"""
import csv
import io
import urllib.request
from pathlib import Path

OUT = Path(__file__).resolve().parent.parent / "pennywise/data/nse500.csv"
BASE = "https://nsearchives.nseindia.com/content/indices/"
LISTS = {
    "large_cap": "ind_nifty100list.csv",
    "mid_cap": "ind_niftymidcap150list.csv",
    "small_cap": "ind_niftysmallcap250list.csv",
}
# NSE industry -> PennyWise sector. An unknown industry stops the update, so a
# new NSE label can't slip in unmapped.
SECTORS = {
    "Automobile and Auto Components": "Consumer Goods",
    "Capital Goods": "Industrials",
    "Chemicals": "Materials",
    "Construction": "Industrials",
    "Construction Materials": "Materials",
    "Consumer Durables": "Consumer Goods",
    "Consumer Services": "Consumer Goods",
    "Diversified": "Industrials",
    "Fast Moving Consumer Goods": "Consumer Goods",
    "Financial Services": "Financial Services",
    "Forest Materials": "Materials",
    "Healthcare": "Healthcare",
    "Information Technology": "Information Technology",
    "Media Entertainment & Publication": "Communication Services",
    "Metals & Mining": "Materials",
    "Oil Gas & Consumable Fuels": "Energy",
    "Power": "Energy",
    "Realty": "Real Estate",
    "Services": "Industrials",
    "Telecommunication": "Communication Services",
    "Textiles": "Consumer Goods",
    "Utilities": "Utilities",
}

rows = []
for bucket, name in LISTS.items():
    req = urllib.request.Request(BASE + name, headers={"User-Agent": "Mozilla/5.0"})
    text = urllib.request.urlopen(req, timeout=30).read().decode("utf-8-sig")
    for r in csv.DictReader(io.StringIO(text)):
        if r["Symbol"].startswith("DUMMY"):  # placeholder during a corporate action
            continue
        rows.append([r["Symbol"], r["ISIN Code"], SECTORS[r["Industry"].strip()], bucket])
if len({r[0] for r in rows}) < 480:
    raise SystemExit(f"Only {len(rows)} stocks found; NSE's lists look incomplete.")
with OUT.open("w", newline="") as f:
    w = csv.writer(f, lineterminator="\n")
    w.writerow(["symbol", "isin", "sector", "market_cap_bucket"])
    w.writerows(sorted(rows))
print(f"{len(rows)} stocks -> {OUT.name}")
