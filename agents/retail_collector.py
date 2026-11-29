from datetime import date, timedelta
from agents.base_agent import BaseAgent
from agents.http_util import make_session, TIMEOUT
from config import CITIES, RETAIL_COMMODITIES, RETAIL_MAX_AGE_DAYS
import db

# The Department of Consumer Affairs (DCA) publishes daily retail prices from
# about 550 centres, but its own report page asks for a CAPTCHA. This API, run
# by the independent reclaimchennai.city project, republishes the same reports
# daily. One /map call returns every centre's prices for one day.
API = "https://cpi.reclaimchennai.city/api"
SOURCE = "DCA via cpi.reclaimchennai.city"


class RetailCollector(BaseAgent):
    """
    Collector agent for retail (shop) prices of staple foods.
    For each tracked city, takes the most recent DCA report from the last
    RETAIL_MAX_AGE_DAYS days (centres skip some days, e.g. weekends).
    Returns: list of {city, category, commodity, price, unit, source, id}
    """

    def run(self, input_data=None):
        session = make_session()
        meta = self._get(session, "/meta")
        centres = self._centre_ids(meta["centres"])
        commodity_ids = self._commodity_ids(meta["commodities"])

        dates = self._get(session, "/dates", limit=RETAIL_MAX_AGE_DAYS + 2)["dates"]
        oldest_ok = (date.today() - timedelta(days=RETAIL_MAX_AGE_DAYS)).isoformat()
        dates = [d for d in dates if d >= oldest_ok]          # newest first
        if not dates:
            self.logger.warning(f"  no DCA report in the last {RETAIL_MAX_AGE_DAYS} days")
            return []

        results, pending = [], set(centres)
        for day in dates:
            if not pending:
                break
            table = self._get(session, "/map", date=day)
            if table.get("date") != day:     # the API can answer with a nearby date
                continue
            prices = table.get("centres", {})
            for city in sorted(pending):
                row = prices.get(str(centres[city]))
                if not row:
                    continue
                pending.discard(city)
                for app_name, (unit, cid) in commodity_ids.items():
                    price = row.get(str(cid))
                    if not price or price <= 0:
                        continue
                    reading = {"city": city, "category": "retail", "commodity": app_name,
                               "price": float(price), "unit": unit,
                               "source": f"{SOURCE} ({day})"}
                    reading["id"] = db.insert_reading(**reading)
                    results.append(reading)
                self.logger.info(f"  {city}: retail prices from the {day} report")

        for city in sorted(pending):
            self.logger.warning(f"  {city}: no DCA retail report in the last {RETAIL_MAX_AGE_DAYS} days")
        return results

    def _get(self, session, path, **params):
        resp = session.get(API + path, params=params, timeout=TIMEOUT)
        resp.raise_for_status()
        return resp.json()

    def _centre_ids(self, centre_list):
        by_title = {c["title"].lower(): c["id"] for c in centre_list}
        ids = {}
        for city in CITIES:
            cid = by_title.get(city.lower())
            if cid is None:
                self.logger.warning(f"  {city}: no DCA centre with that name — skipping")
            else:
                ids[city] = cid
        return ids

    def _commodity_ids(self, commodity_list):
        by_name = {c["name"]: c["id"] for c in commodity_list}
        ids = {}
        for app_name, (feed_name, unit) in RETAIL_COMMODITIES.items():
            cid = by_name.get(feed_name)
            if cid is None:
                self.logger.warning(f"  {app_name}: '{feed_name}' not in the DCA commodity list — skipping")
            else:
                ids[app_name] = (unit, cid)
        return ids
