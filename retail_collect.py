"""
All-India average retail prices from the Department of Consumer Affairs Price
Monitoring System (https://fcainfoweb.nic.in/).

These are the official national figures, read from the department's own site.
City-by-city retail prices are a separate collector, agents/retail_collector.py.

    python retail_collect.py          fetch today's table and store it
    python retail_collect.py --show   print the latest stored table

Everything fetched is kept in a local file (data/retail.db, git-ignored). The
items the dashboard shows in its retail section are also handed to the site with
the mandi bundle (mandi_export.py), credited to the department as its terms ask.

Only the openly readable home page is requested; the report pages behind a
captcha are not used.
"""
import os
import re
import sqlite3
import sys
from datetime import datetime, timedelta
from html.parser import HTMLParser

from agents.http_util import TIMEOUT, make_session
from config import RETAIL_COMMODITIES

URL = "https://fcainfoweb.nic.in/"
DB_PATH = os.getenv("BHAAVSPY_RETAIL_DB", "data/retail.db")

# Items whose unit is clear from the table heading (Rs/kg). The page lists others
# (milk, ghee, eggs, spices, ...) under the same heading although their values
# cannot all be per kg, so those are stored with no unit until it is confirmed.
PER_KG = {
    "Rice", "Wheat", "Atta (Wheat)", "Gram Dal", "Tur/Arhar Dal", "Urad Dal",
    "Moong Dal", "Masoor Dal", "Broken Rice", "Potato", "Onion", "Tomato",
    "Sugar", "Gur", "Tea Loose", "Salt Pack (Iodised)",
}


class _RetailTable(HTMLParser):
    """Picks the date and the name/price spans of the retail grids."""

    CELL = re.compile(r"^GridViewRetailGroup\w+?_ctl(\d+)_lbl(CommName|Prices)$")

    def __init__(self):
        super().__init__()
        self.date_text = ""
        self.cells = {}          # (grid, row) -> {"CommName": ..., "Prices": ...}
        self._target = None

    def handle_starttag(self, tag, attrs):
        if tag != "span":
            return
        span_id = dict(attrs).get("id") or ""
        match = self.CELL.match(span_id)
        if span_id == "lblDate1":
            self._target = "date"
        elif match:
            self._target = ((span_id.split("_")[0], match.group(1)), match.group(2))

    def handle_endtag(self, tag):
        if tag == "span":
            self._target = None

    def handle_data(self, data):
        if self._target == "date":
            self.date_text += data
        elif self._target:
            row, field = self._target
            cell = self.cells.setdefault(row, {})
            cell[field] = cell.get(field, "") + data


def parse(page):
    """(ISO date, [(item, price), ...]) from the home page HTML."""
    table = _RetailTable()
    table.feed(page)
    date = datetime.strptime(table.date_text.strip(), "%d/%m/%Y").date().isoformat()
    rows = []
    for cell in table.cells.values():
        name = " ".join(cell.get("CommName", "").split())
        try:
            price = float(cell.get("Prices", "").strip())
        except ValueError:
            continue
        if name and price > 0:
            rows.append((name, price))
    if len(rows) < 20:      # the page normally has about 40; fewer means it changed
        raise ValueError(f"only {len(rows)} retail prices found; has the page layout changed?")
    return date, rows


def connect():
    os.makedirs(os.path.dirname(DB_PATH) or ".", exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS retail_prices (
            price_date TEXT NOT NULL,   -- the "As on" date the site shows
            item       TEXT NOT NULL,   -- name as published
            price      REAL NOT NULL,   -- rupees
            unit       TEXT,            -- 'per_kg', or NULL when not confirmed
            fetched_at TEXT NOT NULL,
            PRIMARY KEY (price_date, item)
        )""")
    return conn


def store(date, rows):
    now = datetime.utcnow().isoformat()
    conn = connect()
    with conn:
        conn.executemany(
            "INSERT OR REPLACE INTO retail_prices VALUES (?, ?, ?, ?, ?)",
            [(date, item, price, "per_kg" if item in PER_KG else None, now) for item, price in rows],
        )
    conn.close()


def national_rows(days=60):
    """Stored averages for the dashboard's retail items, under their app names."""
    if not os.path.exists(DB_PATH):
        return []
    app_name = {feed: name for name, (feed, _) in RETAIL_COMMODITIES.items()}
    since = (datetime.utcnow() - timedelta(days=days)).date().isoformat()
    conn = connect()
    rows = conn.execute(
        "SELECT price_date, item, price FROM retail_prices WHERE price_date >= ? ORDER BY price_date, item",
        (since,)).fetchall()
    conn.close()
    return [{"price_date": d, "item": app_name[i], "price": p} for d, i, p in rows if i in app_name]


def show():
    conn = connect()
    rows = conn.execute(
        """SELECT price_date, item, price, unit FROM retail_prices
           WHERE price_date = (SELECT MAX(price_date) FROM retail_prices)
           ORDER BY rowid""").fetchall()
    days = conn.execute("SELECT COUNT(DISTINCT price_date) FROM retail_prices").fetchone()[0]
    conn.close()
    if not rows:
        print("Nothing stored yet.")
        return
    print(f"All-India average retail prices as on {rows[0][0]} ({days} day(s) stored)")
    for _, item, price, unit in rows:
        print(f"  {item:<24} {price:>9.2f}  {'per kg' if unit else 'unit not confirmed'}")


def main():
    if "--show" in sys.argv:
        show()
        return
    response = make_session().get(URL, timeout=TIMEOUT)
    response.raise_for_status()
    date, rows = parse(response.text)
    store(date, rows)
    print(f"stored {len(rows)} retail prices as on {date} -> {DB_PATH}")


if __name__ == "__main__":
    main()
