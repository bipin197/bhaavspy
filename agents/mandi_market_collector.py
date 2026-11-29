import os
from datetime import datetime
from agents.base_agent import BaseAgent
from agents.http_util import make_session, TIMEOUT
import statistics
from config import CITIES, MANDI_COMMODITIES, DATA_GOV_API_KEY
import db

API_URL = "https://api.data.gov.in/resource/9ef84268-d588-465a-a308-a864a43d0070"
PAGE_SIZE = 1000
MAX_PAGES = 40          # safety cap: 40,000 records


class MandiMarketCollector(BaseAgent):
    """
    Stores every record of the data.gov.in mandi dataset (all states, markets,
    commodities and varieties) with min / modal / max price. Powers the
    "Mandi prices" explorer. It also builds one reading per tracked city and
    commodity (median modal price of that city's mandis, ₹/quintal → ₹/kg) from
    the same download, and returns those for the anomaly pipeline.
    """

    def run(self, input_data=None):
        if os.getenv("SKIP_MANDI_FETCH"):
            self.logger.info("  SKIP_MANDI_FETCH set — mandi data comes from the Mac bundle")
            return []
        if not DATA_GOV_API_KEY:
            self.logger.warning("DATA_GOV_API_KEY is empty — set it in .env")
            return []

        session = make_session()
        rows, offset = [], 0
        for _ in range(MAX_PAGES):
            resp = session.get(API_URL, timeout=TIMEOUT, params={
                "api-key": DATA_GOV_API_KEY, "format": "json",
                "limit": PAGE_SIZE, "offset": offset,
            })
            resp.raise_for_status()
            records = resp.json().get("records", [])
            rows.extend(r for r in map(self._parse, records) if r)
            if len(records) < PAGE_SIZE:
                break
            offset += PAGE_SIZE

        stored = db.upsert_mandi_prices(rows) if rows else 0
        self.logger.info(f"  stored {stored} market prices")
        return self._city_readings(rows)

    def _city_readings(self, rows):
        by_city = {c.lower(): c for c in CITIES}
        names = {}                       # feed commodity name -> app name
        for app_name, feed_names in MANDI_COMMODITIES.items():
            for n in feed_names:
                names[n] = app_name
        groups = {}
        for r in rows:
            city, app = by_city.get(r["district"].lower()), names.get(r["commodity"])
            if city and app:
                groups.setdefault((city, app), []).append(r["modal_price"] / 100)
        results = []
        for (city, app), prices in sorted(groups.items()):
            price = round(statistics.median(prices), 2)
            reading = {"city": city, "category": "mandi", "commodity": app,
                       "price": price, "unit": "per_kg", "source": "data.gov.in"}
            reading["id"] = db.insert_reading(**reading)
            results.append(reading)
            self.logger.info(f"  {city} {app}: ₹{price}/kg ({len(prices)} market rows)")
        return results

    @staticmethod
    def _parse(rec):
        try:
            modal = float(rec["modal_price"])
            date = datetime.strptime(rec["arrival_date"], "%d/%m/%Y").date().isoformat()
        except (KeyError, TypeError, ValueError):
            return None
        if modal <= 0:
            return None

        def num(v):
            try:
                v = float(v)
                return v if v > 0 else None
            except (TypeError, ValueError):
                return None

        text = lambda k: str(rec.get(k) or "").strip()
        if not (text("market") and text("commodity")):
            return None
        return {
            "state": text("state"), "district": text("district"),
            "market": text("market"), "commodity": text("commodity"),
            "variety": text("variety"), "grade": text("grade"),
            "arrival_date": date,
            "min_price": num(rec.get("min_price")), "max_price": num(rec.get("max_price")),
            "modal_price": modal,
        }
