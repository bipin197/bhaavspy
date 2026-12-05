"""
Shared data layer for the dashboard: reads the SQLite database and assembles
the JSON the dashboard page renders. Used by both the live local server
(dashboard.py) and the static publisher (publish.py).
"""
import os
import sqlite3
from datetime import datetime, timedelta

from config import CITIES, MANDI_COMMODITIES, RETAIL_COMMODITIES

COMMODITIES = ["petrol", "diesel"] + list(MANDI_COMMODITIES) + list(RETAIL_COMMODITIES)
UNITS = {"petrol": "₹/litre", "diesel": "₹/litre",
         **{c: "₹/litre" for c, (_, u) in RETAIL_COMMODITIES.items() if u == "per_litre"}}
STALE_AFTER_HOURS = 8
BATCH_WINDOW_MIN = 20          # readings this close together = one collection run


# ── database ─────────────────────────────────────────────────────────────────
def connect(path):
    if not os.path.exists(path):
        return None
    conn = sqlite3.connect(f"file:{os.path.abspath(path)}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    return conn


def iso(dt):
    return dt.isoformat()


def parse(ts):
    return datetime.fromisoformat(ts)


# ── data assembly ────────────────────────────────────────────────────────────
def build_prices(conn):
    """Latest price per city/commodity, plus the change vs an earlier reading."""
    cutoff = iso(datetime.utcnow() - timedelta(days=30))
    rows = conn.execute(
        """SELECT city, commodity, price, fetched_at FROM price_readings
           WHERE fetched_at >= ? ORDER BY fetched_at DESC""",
        (cutoff,),
    ).fetchall()

    by_key = {}
    for r in rows:                      # newest first
        by_key.setdefault((r["city"], r["commodity"]), []).append(r)

    cells = {}
    for (city, commodity), rs in by_key.items():
        latest = rs[0]
        prev = None
        for r in rs[1:]:                # first reading at least 1h older than latest
            if parse(latest["fetched_at"]) - parse(r["fetched_at"]) >= timedelta(hours=1):
                prev = r
                break
        pct = None
        if prev and prev["price"] > 0:
            pct = round((latest["price"] - prev["price"]) / prev["price"] * 100, 1)
        cells[f"{city}|{commodity}"] = {
            "price": round(latest["price"], 2),
            "at": latest["fetched_at"],
            "prev_price": round(prev["price"], 2) if prev else None,
            "prev_at": prev["fetched_at"] if prev else None,
            "pct": pct,
        }
    return cells


def build_series(conn, commodity, days):
    cutoff = iso(datetime.utcnow() - timedelta(days=days))
    rows = conn.execute(
        """SELECT city, price, fetched_at FROM price_readings
           WHERE commodity = ? AND fetched_at >= ? ORDER BY fetched_at ASC""",
        (commodity, cutoff),
    ).fetchall()
    series = {c: [] for c in CITIES}
    for r in rows:
        if r["city"] in series:
            series[r["city"]].append([r["fetched_at"], round(r["price"], 2)])
    return series


def build_anomalies(conn, days=7):
    cutoff = iso(datetime.utcnow() - timedelta(days=days))
    rows = conn.execute(
        """SELECT id, city, category, commodity, price, national_avg, z_score,
                  pct_change_24h, reason, detected_at
           FROM anomalies WHERE detected_at >= ?
           ORDER BY detected_at DESC, ABS(z_score) DESC LIMIT 1000""",
        (cutoff,),
    ).fetchall()
    # Older runs re-flagged the same anomaly every time; show each once, with a count.
    seen = {}
    for r in rows:                                   # newest first
        key = (r["city"], r["commodity"], r["reason"], round(r["price"], 2))
        if key in seen:
            seen[key]["count"] += 1
            seen[key]["first_detected"] = r["detected_at"]
        else:
            seen[key] = dict(r, count=1, first_detected=r["detected_at"])
    return list(seen.values())[:100]


def build_digest(conn):
    row = conn.execute(
        "SELECT summary, created_at FROM digests ORDER BY id DESC LIMIT 1"
    ).fetchone()
    return dict(row) if row else None


def latest_batch(conn, category):
    """Readings from the most recent collection run of a category."""
    last = conn.execute(
        "SELECT MAX(fetched_at) AS t FROM price_readings WHERE category = ?",
        (category,),
    ).fetchone()["t"]
    if not last:
        return None, []
    start = iso(parse(last) - timedelta(minutes=BATCH_WINDOW_MIN))
    rows = conn.execute(
        """SELECT city, commodity FROM price_readings
           WHERE category = ? AND fetched_at >= ?""",
        (category, start),
    ).fetchall()
    return last, rows


def build_national(conn):
    """Latest all-India average retail price per item."""
    try:
        rows = conn.execute(
            "SELECT item, price, price_date FROM national_retail ORDER BY price_date ASC").fetchall()
    except sqlite3.OperationalError:          # database from before this feature
        return {}
    return {r["item"]: {"price": r["price"], "date": r["price_date"]} for r in rows}


def build_status(conn):
    total = conn.execute("SELECT COUNT(*) AS n FROM price_readings").fetchone()["n"]
    last_any = conn.execute("SELECT MAX(fetched_at) AS t FROM price_readings").fetchone()["t"]
    anomalies_24h = conn.execute(
        "SELECT COUNT(*) AS n FROM anomalies WHERE detected_at >= ?",
        (iso(datetime.utcnow() - timedelta(hours=24)),),
    ).fetchone()["n"]

    petrol_at, petrol_rows = latest_batch(conn, "petrol")
    petrol_got = {r["city"] for r in petrol_rows}
    petrol_missing = [c for c in CITIES if c not in petrol_got] if petrol_at else list(CITIES)

    mandi_at, mandi_rows = latest_batch(conn, "mandi")
    mandi_got = {(r["city"], r["commodity"]) for r in mandi_rows}
    # Not every city reports every commodity on every day, so "expected" means the
    # city/commodity pairs that have reported at some point in the last 14 days.
    seen = conn.execute(
        """SELECT COUNT(*) AS n FROM (SELECT DISTINCT city, commodity FROM price_readings
           WHERE category = 'mandi' AND fetched_at >= ?)""",
        (iso(datetime.utcnow() - timedelta(days=14)),),
    ).fetchone()["n"]
    mandi_expected = max(seen, len(mandi_got))

    stale = None
    if last_any:
        age_h = (datetime.utcnow() - parse(last_any)).total_seconds() / 3600
        stale = age_h > STALE_AFTER_HOURS

    return {
        "total_readings": total,
        "last_fetch": last_any,
        "stale": stale,
        "anomalies_24h": anomalies_24h,
        "petrol": {"at": petrol_at, "got": len(petrol_got),
                   "expected": len(CITIES), "missing": petrol_missing},
        "mandi": {"at": mandi_at, "got": len(mandi_got), "expected": mandi_expected},
    }


MANDI_COLUMNS = ["commodity", "variety", "market", "district", "state",
                 "min", "modal", "max", "change", "date"]
MANDI_HISTORY_DAYS = 10
MANDI_MAX_ROWS = 30000


def empty_mandi():
    return {"columns": MANDI_COLUMNS, "rows": [], "latest_date": None}


def build_mandi(conn):
    """Latest price per market + commodity + variety + grade (within the last
    10 days), with the change in modal price since that market's previous
    recorded date. Prices are Rs/quintal. Rows are compact lists, in MANDI_COLUMNS order."""
    cutoff = (datetime.utcnow() - timedelta(days=MANDI_HISTORY_DAYS)).date().isoformat()
    try:
        recs = conn.execute(
            """SELECT state, district, market, commodity, variety, grade, arrival_date,
                      min_price, max_price, modal_price
               FROM mandi_prices WHERE arrival_date >= ?
               ORDER BY state, district, market, commodity, variety, grade, arrival_date""",
            (cutoff,),
        ).fetchall()
    except sqlite3.OperationalError:          # database from before this feature
        return empty_mandi()

    out, prev_key, prev_modal, last = [], None, None, None

    def flush():
        if last is not None:
            out.append(last)

    for r in recs:                            # grouped by key, oldest date first
        key = (r["state"], r["district"], r["market"], r["commodity"], r["variety"], r["grade"])
        if key != prev_key:
            flush()
            prev_key, prev_modal, last = key, None, None
        change = None if prev_modal is None else round(r["modal_price"] - prev_modal, 2)
        last = [r["commodity"], r["variety"], r["market"], r["district"], r["state"],
                r["min_price"], r["modal_price"], r["max_price"], change, r["arrival_date"]]
        prev_modal = r["modal_price"]
    flush()

    out.sort(key=lambda x: (x[0].lower(), x[2].lower()))
    latest = max((x[9] for x in out), default=None)
    return {"columns": MANDI_COLUMNS, "rows": out[:MANDI_MAX_ROWS], "latest_date": latest}


def build_mandi_payload(db_path):
    conn = connect(db_path)
    if conn is None:
        return empty_mandi()
    try:
        return build_mandi(conn)
    finally:
        conn.close()


def empty_payload():
    return {
        "ready": False, "cities": CITIES, "commodities": COMMODITIES, "units": UNITS,
        "prices": {}, "national": {}, "series": {c: [] for c in CITIES}, "anomalies": [],
        "digest": None, "status": None,
    }


def build_payload(db_path, commodity, days):
    conn = connect(db_path)
    if conn is None:
        return empty_payload()
    try:
        return {
            "ready": True,
            "cities": CITIES,
            "commodities": COMMODITIES,
            "units": UNITS,
            "prices": build_prices(conn),
            "national": build_national(conn),
            "series": build_series(conn, commodity, days),
            "anomalies": build_anomalies(conn),
            "digest": build_digest(conn),
            "status": build_status(conn),
            "server_time": iso(datetime.utcnow()),
        }
    finally:
        conn.close()


def build_static_payload(db_path, days=30):
    """One snapshot with every commodity's series, for the static published page."""
    conn = connect(db_path)
    if conn is None:
        return empty_payload()
    try:
        payload = build_payload(db_path, COMMODITIES[0], days)
        payload.pop("series", None)
        payload["series_all"] = {c: build_series(conn, c, days) for c in COMMODITIES}
        payload["static"] = True
        payload["mandi"] = build_mandi(conn)
        return payload
    finally:
        conn.close()
