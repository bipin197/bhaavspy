import sqlite3
import json
from datetime import datetime, timedelta
from config import DB_PATH


def get_conn():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    """Create tables if they don't exist."""
    conn = get_conn()
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS price_readings (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            city        TEXT    NOT NULL,
            category    TEXT    NOT NULL,  -- 'petrol' | 'mandi' | 'auto'
            commodity   TEXT    NOT NULL,  -- 'petrol', 'Onion', 'auto_min_fare', etc.
            price       REAL    NOT NULL,
            unit        TEXT    NOT NULL,  -- 'per_litre' | 'per_kg' | 'per_km'
            source      TEXT,
            fetched_at  TEXT    NOT NULL   -- ISO datetime
        );

        CREATE TABLE IF NOT EXISTS anomalies (
            id              INTEGER PRIMARY KEY AUTOINCREMENT,
            city            TEXT    NOT NULL,
            category        TEXT    NOT NULL,
            commodity       TEXT    NOT NULL,
            price           REAL    NOT NULL,
            national_avg    REAL    NOT NULL,
            z_score         REAL    NOT NULL,
            pct_change_24h  REAL,
            reason          TEXT,          -- 'z_score' | 'spike_24h'
            detected_at     TEXT    NOT NULL
        );

        CREATE TABLE IF NOT EXISTS digests (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            summary     TEXT    NOT NULL,
            anomaly_ids TEXT    NOT NULL,  -- JSON array of anomaly IDs
            created_at  TEXT    NOT NULL
        );

        CREATE INDEX IF NOT EXISTS idx_readings_city_commodity
            ON price_readings(city, commodity, fetched_at);

        -- Every mandi/market price from data.gov.in (all states), one row per
        -- market + commodity + variety + grade + arrival date. Prices are Rs/quintal.
        CREATE TABLE IF NOT EXISTS mandi_prices (
            id           INTEGER PRIMARY KEY AUTOINCREMENT,
            state        TEXT NOT NULL,
            district     TEXT NOT NULL,
            market       TEXT NOT NULL,
            commodity    TEXT NOT NULL,
            variety      TEXT NOT NULL DEFAULT '',
            grade        TEXT NOT NULL DEFAULT '',
            arrival_date TEXT NOT NULL,    -- ISO date, YYYY-MM-DD
            min_price    REAL,
            max_price    REAL,
            modal_price  REAL NOT NULL,
            fetched_at   TEXT NOT NULL,
            UNIQUE (state, district, market, commodity, variety, grade, arrival_date)
        );
        CREATE INDEX IF NOT EXISTS idx_mandi_commodity
            ON mandi_prices(commodity, arrival_date);

        -- All-India average retail prices (Department of Consumer Affairs).
        CREATE TABLE IF NOT EXISTS national_retail (
            price_date TEXT NOT NULL,      -- the "As on" date the source shows
            item       TEXT NOT NULL,      -- app name, e.g. 'Onion (retail)'
            price      REAL NOT NULL,
            PRIMARY KEY (price_date, item)
        );
    """)
    conn.commit()
    conn.close()
    print("[db] Schema ready.")


def insert_reading(city, category, commodity, price, unit, source):
    conn = get_conn()
    conn.execute(
        """INSERT INTO price_readings
           (city, category, commodity, price, unit, source, fetched_at)
           VALUES (?, ?, ?, ?, ?, ?, ?)""",
        (city, category, commodity, price, unit, source,
         datetime.utcnow().isoformat()),
    )
    reading_id = conn.execute("SELECT last_insert_rowid()").fetchone()[0]
    conn.commit()
    conn.close()
    return reading_id


def get_recent_readings(commodity, days=14, exclude_ids=()):
    """Return rows for the last N days across all cities.

    exclude_ids: reading ids to leave out (e.g. the current run's own
    readings, so they don't skew their own baseline).
    """
    # Cutoff built in Python in the same ISO format as fetched_at, so the
    # string comparison is consistent (SQLite's datetime() uses a space, not 'T').
    cutoff = (datetime.utcnow() - timedelta(days=days)).isoformat()
    conn = get_conn()
    rows = conn.execute(
        """SELECT id, city, price, fetched_at FROM price_readings
           WHERE commodity = ? AND fetched_at >= ?
           ORDER BY fetched_at DESC""",
        (commodity, cutoff),
    ).fetchall()
    conn.close()
    exclude = set(exclude_ids)
    return [dict(r) for r in rows if r["id"] not in exclude]


def insert_anomaly(city, category, commodity, price,
                   national_avg, z_score, pct_change_24h, reason):
    conn = get_conn()
    cur = conn.execute(
        """INSERT INTO anomalies
           (city, category, commodity, price, national_avg, z_score,
            pct_change_24h, reason, detected_at)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (city, category, commodity, price, national_avg, z_score,
         pct_change_24h, reason, datetime.utcnow().isoformat()),
    )
    conn.commit()
    anomaly_id = cur.lastrowid
    conn.close()
    return anomaly_id


def last_anomaly(city, commodity, days=30):
    """Most recent anomaly for this city and item within `days`, or None."""
    cutoff = (datetime.utcnow() - timedelta(days=days)).isoformat()
    conn = get_conn()
    row = conn.execute(
        """SELECT price, reason, detected_at FROM anomalies
           WHERE city = ? AND commodity = ? AND detected_at >= ?
           ORDER BY detected_at DESC LIMIT 1""",
        (city, commodity, cutoff),
    ).fetchone()
    conn.close()
    return dict(row) if row else None


def get_todays_anomalies():
    conn = get_conn()
    rows = conn.execute(
        """SELECT * FROM anomalies
           WHERE detected_at >= datetime('now', 'start of day')
           ORDER BY z_score DESC"""
    ).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def insert_digest(summary, anomaly_ids):
    conn = get_conn()
    conn.execute(
        """INSERT INTO digests (summary, anomaly_ids, created_at)
           VALUES (?, ?, ?)""",
        (summary, json.dumps(anomaly_ids), datetime.utcnow().isoformat()),
    )
    conn.commit()
    conn.close()


def upsert_national_retail(rows):
    """Insert or update dicts of price_date, item, price."""
    conn = get_conn()
    conn.executemany(
        "INSERT OR REPLACE INTO national_retail (price_date, item, price) VALUES (:price_date, :item, :price)",
        rows)
    conn.commit()
    conn.close()
    return len(rows)


def upsert_mandi_prices(rows):
    """Insert or update mandi price rows (dicts). Prices can be revised during
    the day, so an existing row for the same market/commodity/date is updated."""
    now = datetime.utcnow().isoformat()
    conn = get_conn()
    conn.executemany(
        """INSERT INTO mandi_prices
           (state, district, market, commodity, variety, grade, arrival_date,
            min_price, max_price, modal_price, fetched_at)
           VALUES (:state, :district, :market, :commodity, :variety, :grade,
                   :arrival_date, :min_price, :max_price, :modal_price, :fetched_at)
           ON CONFLICT (state, district, market, commodity, variety, grade, arrival_date)
           DO UPDATE SET min_price = excluded.min_price,
                         max_price = excluded.max_price,
                         modal_price = excluded.modal_price,
                         fetched_at = excluded.fetched_at""",
        [{**r, "fetched_at": now} for r in rows],
    )
    conn.commit()
    conn.close()
    return len(rows)
