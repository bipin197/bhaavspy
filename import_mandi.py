"""
Merge a bundle made by mandi_export.py into the main database.

    python import_mandi.py BUNDLE.json

Market prices are upserted (same market/commodity/date updates in place).
City readings are added once, keyed by city + commodity + original timestamp.
"""
import json
import sys
from datetime import date

import db
from config import RETAIL_COMMODITIES

MARKET_COLS = ("state", "district", "market", "commodity", "variety", "grade",
               "arrival_date", "min_price", "max_price", "modal_price")
READING_COLS = ("city", "category", "commodity", "price", "unit", "source", "fetched_at")


def clean_market(m):
    row = {k: m.get(k) for k in MARKET_COLS}
    if not all(isinstance(row[k], str) and row[k] for k in ("state", "district", "market", "commodity", "arrival_date")):
        return None
    row["variety"] = row["variety"] or ""
    row["grade"] = row["grade"] or ""
    try:
        row["modal_price"] = float(row["modal_price"])
        for k in ("min_price", "max_price"):
            row[k] = None if row[k] is None else float(row[k])
    except (TypeError, ValueError):
        return None
    return row if row["modal_price"] > 0 else None


def clean_national(n):
    try:
        row = {"price_date": date.fromisoformat(n["price_date"]).isoformat(),
               "item": n["item"], "price": float(n["price"])}
    except (KeyError, TypeError, ValueError):
        return None
    return row if row["item"] in RETAIL_COMMODITIES and row["price"] > 0 else None


def main(path):
    with open(path) as f:
        bundle = json.load(f)
    db.init_db()

    market = [r for r in map(clean_market, bundle.get("market_prices", [])) if r]
    stored = db.upsert_mandi_prices(market) if market else 0

    national = [r for r in map(clean_national, bundle.get("national_retail", [])) if r]
    if national:
        db.upsert_national_retail(national)

    conn = db.get_conn()
    added = 0
    for r in bundle.get("readings", []):
        try:
            row = tuple(r[k] for k in READING_COLS)
            price = float(r["price"])
        except (KeyError, TypeError, ValueError):
            continue
        if r["category"] != "mandi" or price <= 0:
            continue
        exists = conn.execute(
            "SELECT 1 FROM price_readings WHERE city=? AND commodity=? AND fetched_at=? AND category='mandi'",
            (r["city"], r["commodity"], r["fetched_at"])).fetchone()
        if not exists:
            conn.execute(
                "INSERT INTO price_readings (city, category, commodity, price, unit, source, fetched_at) "
                "VALUES (?,?,?,?,?,?,?)", row)
            added += 1
    conn.commit()
    conn.close()
    print(f"[import] bundle from {bundle.get('exported_at')}: "
          f"{stored} market prices upserted, {added} new city readings, "
          f"{len(national)} all-India retail averages")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    main(sys.argv[1])
