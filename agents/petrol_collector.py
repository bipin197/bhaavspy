import re
from agents.base_agent import BaseAgent
from agents.http_util import make_session, TIMEOUT
from config import CITIES
import db

# mypetrolprice.com identifies a city by a NUMERIC ID in the URL; the name
# part of the URL is ignored. e.g. /3/Petrol-price-in-Mumbai  (3 = Mumbai).
# IDs were looked up from the site's own city links.
CITY_ID = {
    "Delhi":     (2,  "Delhi"),
    "Mumbai":    (3,  "Mumbai"),
    "Kolkata":   (4,  "Kolkata"),
    "Chennai":   (5,  "Chennai"),
    "Bengaluru": (6,  "Bengaluru"),
    "Pune":      (7,  "Pune"),
    "Hyderabad": (8,  "Hyderabad"),
    "Ahmedabad": (10, "Ahmedabad"),
}

URL = "https://www.mypetrolprice.com/{id}/{label}-price-in-{slug}"
FUELS = [("petrol", "Petrol"), ("diesel", "Diesel")]   # (commodity name, label on the site)

# The page states the price in plain text, e.g.
# "Today's Petrol price in Mumbai is ₹ 111.21 per litre."
def price_re(label):
    return re.compile(label + r" price in ([A-Za-z ]+?) is (?:₹|&#8377;|&#x20B9;)\s*([\d.]+) per litre")


class PetrolCollector(BaseAgent):
    """
    Collector agent for petrol and diesel prices.
    Scrapes mypetrolprice.com for each tracked city.
    Returns: list of {city, category, commodity, price, unit, source, id}
    """

    def run(self, input_data=None):
        session = make_session()
        results = []
        for city in CITIES:
            entry = CITY_ID.get(city)
            if not entry:
                self.logger.warning(f"  {city}: no mypetrolprice id configured — skipping")
                continue
            city_id, slug = entry
            for fuel, label in FUELS:
                url = URL.format(id=city_id, label=label, slug=slug)
                try:
                    resp = session.get(url, timeout=TIMEOUT)
                    resp.raise_for_status()
                    price = self._parse_price(resp.text, label, expected_city=slug)
                    if price is None:
                        self.logger.warning(f"  {city} {fuel}: price not found on page — layout may have changed")
                        continue
                    reading = {
                        "city": city,
                        "category": "petrol",          # fuel prices share one category
                        "commodity": fuel,
                        "price": price,
                        "unit": "per_litre",
                        "source": url,
                    }
                    reading["id"] = db.insert_reading(**reading)
                    results.append(reading)
                    self.logger.info(f"  {city} {fuel}: ₹{price}/litre")
                except Exception as e:
                    self.logger.warning(f"  {city} {fuel}: fetch failed — {e}")
        return results

    def _parse_price(self, html, label, expected_city):
        m = price_re(label).search(html)
        if not m:
            return None
        page_city, price = m.group(1).strip(), m.group(2)
        # Guard against a wrong id: the page must be about the city we asked for.
        if page_city.lower() != expected_city.lower():
            self.logger.warning(f"  expected {expected_city} but page is for {page_city} — skipping")
            return None
        try:
            return float(price)
        except ValueError:
            return None
