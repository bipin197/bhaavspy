from agents.base_agent import BaseAgent

VALID_UNITS = {"per_litre", "per_kg", "per_km"}

UNIT_ALIASES = {
    "litre": "per_litre",
    "/litre": "per_litre",
    "kg": "per_kg",
    "/kg": "per_kg",
    "km": "per_km",
    "/km": "per_km",
}


class NormaliserAgent(BaseAgent):
    """
    Takes the combined raw output of all collector agents and:
    1. Validates required fields
    2. Normalises unit strings
    3. Deduplicates (same city + commodity within a run)
    4. Filters out obviously bad prices (zero, negative, unrealistic)

    Returns a clean list ready for anomaly detection.
    """

    # Sanity bounds: (min_price, max_price) in normalised unit
    PRICE_BOUNDS = {
        "petrol":           (50.0,  150.0),   # ₹/litre
        "diesel":           (50.0,  150.0),
        "Onion":            (5.0,   200.0),   # ₹/kg
        "Tomato":           (5.0,   300.0),
        "Potato":           (5.0,   100.0),
        "Rice":             (20.0,  200.0),
        "Wheat":            (15.0,  100.0),
        "Tur Dal":          (50.0,  350.0),
        "Moong Dal":        (50.0,  350.0),
        "Urad Dal":         (50.0,  350.0),
        "Chana Dal":        (30.0,  250.0),
        "Banana":           (3.0,   200.0),
        "Apple":            (20.0,  500.0),
        "Orange":           (10.0,  300.0),
        "auto_min_fare":    (5.0,   100.0),   # ₹/km
        # Retail (shop) prices, ₹/kg or ₹/litre
        "Rice (retail)":          (20.0,  250.0),
        "Wheat (retail)":         (15.0,  150.0),
        "Atta (retail)":          (15.0,  150.0),
        "Tur Dal (retail)":       (50.0,  400.0),
        "Moong Dal (retail)":     (50.0,  400.0),
        "Urad Dal (retail)":      (50.0,  400.0),
        "Chana Dal (retail)":     (40.0,  300.0),
        "Masoor Dal (retail)":    (40.0,  300.0),
        "Onion (retail)":         (5.0,   250.0),
        "Potato (retail)":        (5.0,   150.0),
        "Tomato (retail)":        (5.0,   300.0),
        "Banana (retail)":        (5.0,   250.0),
        "Sugar (retail)":         (25.0,  150.0),
        "Milk (retail)":          (25.0,  150.0),
        "Mustard Oil (retail)":   (80.0,  450.0),
        "Sunflower Oil (retail)": (80.0,  450.0),
        "Salt (retail)":          (5.0,   80.0),
    }

    def run(self, input_data=None):
        raw = input_data or []
        seen = set()
        clean = []

        for item in raw:
            # Validate required keys
            if not all(k in item for k in ("city", "commodity", "price", "unit")):
                self.logger.warning(f"Skipping incomplete record: {item}")
                continue

            # Normalise unit
            unit = UNIT_ALIASES.get(item["unit"], item["unit"])
            if unit not in VALID_UNITS:
                self.logger.warning(f"Unknown unit '{item['unit']}' — skipping")
                continue

            # Sanity-check price
            bounds = self.PRICE_BOUNDS.get(item["commodity"])
            if bounds:
                lo, hi = bounds
                if not (lo <= item["price"] <= hi):
                    self.logger.warning(
                        f"Price out of bounds for {item['city']} {item['commodity']}: "
                        f"₹{item['price']} (expected {lo}–{hi}) — skipping"
                    )
                    continue

            # Deduplicate within this run (city + commodity)
            dedup_key = (item["city"], item["commodity"])
            if dedup_key in seen:
                self.logger.debug(f"Duplicate: {dedup_key} — keeping first")
                continue
            seen.add(dedup_key)

            clean.append({**item, "unit": unit})

        self.logger.info(f"  {len(raw)} raw → {len(clean)} clean records")
        return clean
