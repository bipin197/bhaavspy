"""
Agentic summariser: instead of formatting a fixed list, the model investigates
the anomalies using tools, then writes the digest.

Loop: model decides -> calls tools -> sees results -> decides again -> final digest.
Which model runs it is a setting (BHAAVSPY_PROVIDER / BHAAVSPY_MODEL, see agents/llm.py).
"""
import json
import statistics
from agents import llm
from agents.base_agent import BaseAgent
from config import CITIES
import db

MAX_STEPS = 8              # hard cap so the agent can't loop forever
MAX_TOKENS = 4000          # Claude's reasoning counts toward this, so leave room for the digest

TOOLS = [
    {
        "name": "get_price_history",
        "description": "Recent price readings for one commodity in one city (newest first).",
        "parameters": {
            "type": "object",
            "properties": {
                "commodity": {"type": "string"},
                "city": {"type": "string", "enum": CITIES},
                "days": {"type": "integer", "default": 14},
            },
            "required": ["commodity", "city"],
        },
    },
    {
        "name": "compare_cities",
        "description": "Latest price of a commodity in every tracked city, plus mean and stdev.",
        "parameters": {
            "type": "object",
            "properties": {"commodity": {"type": "string"}},
            "required": ["commodity"],
        },
    },
]


def _get_price_history(commodity, city, days=14):
    rows = [r for r in db.get_recent_readings(commodity, days) if r["city"] == city]
    return rows[:20]


def _compare_cities(commodity):
    latest = {}
    for r in db.get_recent_readings(commodity, days=2):
        latest.setdefault(r["city"], r["price"])  # rows are newest-first
    prices = list(latest.values())
    return {
        "latest_by_city": latest,
        "mean": round(statistics.mean(prices), 2) if prices else None,
        "stdev": round(statistics.stdev(prices), 2) if len(prices) > 1 else None,
    }


LOCAL_TOOLS = {
    "get_price_history": _get_price_history,
    "compare_cities": _compare_cities,
}

SYSTEM = """You are BhaavSpy, a price analyst for Indian cities.
You are given anomalies flagged by a statistical detector. Investigate before writing:
check history to see if each is a real shift or a one-off, and compare across cities.
You have no access to news or the web, so do not claim a cause (taxes, festivals,
weather, supply issues) as fact; if you mention one, label it a possibility.
Finish with a 4-6 line flowing-prose digest (no bullets, use ₹, factual tone),
ending with one sentence on what to watch in the next 24 hrs."""


class AgenticSummariser(BaseAgent):
    def run(self, input_data=None):
        anomalies = input_data or []
        if not anomalies:
            summary = "No significant price anomalies detected today across tracked cities."
        else:
            summary = self._investigate(anomalies)

        db.insert_digest(summary, [a["id"] for a in anomalies if "id" in a])
        print("\n" + summary + "\n")
        return [{"summary": summary, "anomaly_count": len(anomalies)}]

    def _investigate(self, anomalies):
        conv = llm.conversation(SYSTEM, TOOLS, MAX_TOKENS)
        self.logger.info(f"  model: {conv.label}")
        tokens_in = tokens_out = 0
        reply = conv.ask("Today's flagged anomalies:\n" + json.dumps(anomalies, indent=2, default=str))

        for step in range(MAX_STEPS):
            tokens_in += reply.tokens_in
            tokens_out += reply.tokens_out
            if reply.stop != "tool":
                self.logger.info(f"  usage: {tokens_in} in / {tokens_out} out tokens")
                if reply.stop == "max_tokens":
                    self.logger.warning("  hit the token limit — digest may be cut short")
                return reply.text or f"No digest produced (stop reason: {reply.stop})."

            # Run the local tools the model asked for, feed the results back.
            results = []
            for call in reply.tool_calls:
                self.logger.info(f"  step {step}: {call.name}({call.args})")
                try:
                    out = LOCAL_TOOLS[call.name](**call.args)
                except Exception as e:                 # unknown tool, bad arguments, …
                    out = {"error": str(e)}
                results.append((call, json.dumps(out, default=str)))
            reply = conv.tool_results(results)

        self.logger.info(f"  usage: {tokens_in} in / {tokens_out} out tokens")
        return "Investigation hit the step limit without a final digest."
