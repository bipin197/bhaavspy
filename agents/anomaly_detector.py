import statistics
from datetime import datetime
from agents.base_agent import BaseAgent
from config import ANOMALY_Z_THRESHOLD, PRICE_SPIKE_PCT, ROLLING_WINDOW_DAYS
import db


class AnomalyDetector(BaseAgent):
    """
    For each normalised reading, checks two conditions:

    1. Z-score anomaly: city price deviates more than ANOMALY_Z_THRESHOLD
       standard deviations from the national rolling average (last 14 days).

    2. 24hr spike: city price changed more than PRICE_SPIKE_PCT% vs
       the same city's most recent prior reading.

    Detected anomalies are persisted to the anomalies table.
    Returns a list of anomaly dicts for the summariser.

    Repeats are suppressed: a city/item already flagged is not flagged again
    while its price is unchanged (within REFLAG_MIN_MOVE_PCT), and never more
    than once per REFLAG_MIN_HOURS. Otherwise a city that is always dearer than
    the rest (e.g. Hyderabad diesel) would be re-flagged on every run.
    """
    REFLAG_MIN_MOVE_PCT = 1.0
    REFLAG_MIN_HOURS = 24

    def run(self, input_data=None):
        readings = input_data or []
        anomalies = []
        # Exclude this run's own readings so they don't skew their own baseline
        current_ids = {r["id"] for r in readings if "id" in r}
        now = datetime.utcnow()

        for reading in readings:
            commodity = reading["commodity"]
            city = reading["city"]
            price = reading["price"]

            history = db.get_recent_readings(
                commodity, days=ROLLING_WINDOW_DAYS, exclude_ids=current_ids
            )
            if len(history) < 3:
                # Not enough data yet to compute stats
                continue

            prices = [r["price"] for r in history]
            national_avg = statistics.mean(prices)
            national_std = statistics.stdev(prices) if len(prices) > 1 else 0

            z_score = ((price - national_avg) / national_std) if national_std > 0 else 0

            # 24hr spike: use this city's reading closest to 24h ago
            # (accepted only if it is between 12h and 36h old)
            pct_change_24h = None
            best, best_gap = None, None
            for r in history:
                if r["city"] != city:
                    continue
                age_h = (now - datetime.fromisoformat(r["fetched_at"])).total_seconds() / 3600
                if not 12 <= age_h <= 36:
                    continue
                gap = abs(age_h - 24)
                if best_gap is None or gap < best_gap:
                    best, best_gap = r, gap
            if best and best["price"] > 0:
                pct_change_24h = ((price - best["price"]) / best["price"]) * 100

            flagged = False
            reason = None

            if abs(z_score) >= ANOMALY_Z_THRESHOLD:
                flagged = True
                reason = "z_score"

            if pct_change_24h and abs(pct_change_24h) >= PRICE_SPIKE_PCT:
                flagged = True
                reason = reason or "spike_24h"

            if flagged and self._is_repeat(city, commodity, price, now):
                flagged = False

            if flagged:
                anomaly_id = db.insert_anomaly(
                    city=city,
                    category=reading["category"],
                    commodity=commodity,
                    price=price,
                    national_avg=round(national_avg, 2),
                    z_score=round(z_score, 2),
                    pct_change_24h=round(pct_change_24h, 1) if pct_change_24h else None,
                    reason=reason,
                )
                anomaly = {
                    "id": anomaly_id,
                    "city": city,
                    "commodity": commodity,
                    "price": price,
                    "national_avg": round(national_avg, 2),
                    "z_score": round(z_score, 2),
                    "pct_change_24h": pct_change_24h,
                    "reason": reason,
                }
                anomalies.append(anomaly)
                direction = "above" if price > national_avg else "below"
                self.logger.info(
                    f"  ANOMALY: {city} {commodity} ₹{price} "
                    f"({direction} avg ₹{national_avg:.2f}, z={z_score:.2f})"
                )

        return anomalies

    def _is_repeat(self, city, commodity, price, now):
        last = db.last_anomaly(city, commodity)
        if not last:
            return False
        hours = (now - datetime.fromisoformat(last["detected_at"])).total_seconds() / 3600
        moved = abs(price - last["price"]) / last["price"] * 100 if last["price"] else 100
        if moved < self.REFLAG_MIN_MOVE_PCT:
            self.logger.info(f"  {city} {commodity} ₹{price}: already flagged at this price — not repeated")
            return True
        if hours < self.REFLAG_MIN_HOURS:
            self.logger.info(f"  {city} {commodity} ₹{price}: flagged {hours:.0f}h ago — not repeated within 24h")
            return True
        return False
