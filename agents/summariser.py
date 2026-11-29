import json
import os
from datetime import datetime
import anthropic
from agents.base_agent import BaseAgent
from config import ANTHROPIC_API_KEY
import db


class SummariserAgent(BaseAgent):
    """
    Takes today's anomalies and produces a plain-language digest
    using the Claude API. Saves the digest to the DB and to a JSON file.
    """

    def run(self, input_data=None):
        anomalies = input_data or []

        if not anomalies:
            summary = "No significant price anomalies detected today across tracked cities."
            self.logger.info("No anomalies to summarise.")
        else:
            summary = self._call_claude(anomalies)

        anomaly_ids = [a["id"] for a in anomalies if "id" in a]
        db.insert_digest(summary, anomaly_ids)

        # Save to file
        today = datetime.utcnow().strftime("%Y-%m-%d")
        out_path = f"outputs/digests/{today}.json"
        os.makedirs("outputs/digests", exist_ok=True)
        with open(out_path, "w") as f:
            json.dump({"date": today, "summary": summary, "anomalies": anomalies}, f, indent=2)
        self.logger.info(f"Digest saved to {out_path}")

        print("\n" + "=" * 60)
        print("BHAAVSPY DAILY DIGEST")
        print("=" * 60)
        print(summary)
        print("=" * 60 + "\n")

        return [{"summary": summary, "anomaly_count": len(anomalies)}]

    def _call_claude(self, anomalies):
        client = anthropic.Anthropic(api_key=ANTHROPIC_API_KEY)

        anomaly_text = "\n".join([
            f"- {a['city']}: {a['commodity']} at ₹{a['price']} "
            f"(national avg ₹{a['national_avg']}, z-score {a['z_score']:.1f}"
            + (f", {a['pct_change_24h']:+.1f}% in 24h" if a.get('pct_change_24h') else "")
            + ")"
            for a in anomalies
        ])

        prompt = f"""You are BhaavSpy, a hyperlocal price monitoring tool for Indian cities.

Here are today's price anomalies detected across petrol, mandi agri rates, and auto fares:

{anomaly_text}

Write a concise 4–6 line plain-language digest in English that:
- Highlights the most significant anomalies first
- Mentions likely causes where obvious (e.g. seasonal, festival demand, state tax change)
- Uses ₹ for currency and keeps the tone factual, not alarmist
- Does NOT use bullet points — write flowing sentences
- Ends with one sentence about what to watch in the next 24 hrs
"""

        message = client.messages.create(
            model="claude-sonnet-4-20250514",
            max_tokens=300,
            messages=[{"role": "user", "content": prompt}],
        )
        return message.content[0].text.strip()
