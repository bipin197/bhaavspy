"""
Collect mandi prices from data.gov.in into a throwaway database and write them
to a JSON bundle. Meant for a machine that CAN reach data.gov.in (it blocks
GitHub's and AWS's servers); the cloud workflow later merges the bundle with
import_mandi.py.

    python mandi_export.py OUT.json
Exit code 0 = bundle written, 2 = nothing could be collected.
"""
import hashlib
import json
import os
import sys
import tempfile
from datetime import datetime

tmpdir = tempfile.mkdtemp(prefix="bhaavspy-export-")
os.environ["BHAAVSPY_DB"] = os.path.join(tmpdir, "export.db")   # before config is imported

import db                                              # noqa: E402
import retail_collect                                  # noqa: E402
from agents.mandi_market_collector import MandiMarketCollector  # noqa: E402

MARKET_COLS = ("state", "district", "market", "commodity", "variety", "grade",
               "arrival_date", "min_price", "max_price", "modal_price")
READING_COLS = ("city", "category", "commodity", "price", "unit", "source", "fetched_at")


def main(out_path):
    db.init_db()
    MandiMarketCollector().execute()

    conn = db.get_conn()
    market = [dict(r) for r in conn.execute(
        f"SELECT {','.join(MARKET_COLS)} FROM mandi_prices ORDER BY state, market, commodity, variety, grade")]
    readings = [dict(r) for r in conn.execute(
        f"SELECT {','.join(READING_COLS)} FROM price_readings WHERE category='mandi' ORDER BY id")]
    conn.close()

    if not market and not readings:
        print("Nothing collected — data.gov.in unreachable or empty.")
        return 2

    national = retail_collect.national_rows()

    # Hash of the prices only (no timestamps), so an unchanged snapshot can be skipped.
    basis = json.dumps([[tuple(m.values()) for m in market],
                        [(r["city"], r["commodity"], r["price"]) for r in readings],
                        national], sort_keys=True)
    bundle = {
        "exported_at": datetime.utcnow().isoformat(),
        "content_hash": hashlib.sha256(basis.encode()).hexdigest(),
        "market_prices": market,
        "readings": readings,
        "national_retail": national,
    }
    with open(out_path, "w") as f:
        json.dump(bundle, f, separators=(",", ":"))
    print(f"Bundle: {len(market)} market prices, {len(readings)} city readings -> {out_path}")
    return 0


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    sys.exit(main(sys.argv[1]))
