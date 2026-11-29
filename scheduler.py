"""
BhaavSpy Orchestrator
---------------------
Runs the full agent pipeline once immediately, then on a schedule.

Pipeline:
  [PetrolCollector, MandiMarketCollector, RetailCollector]  <- parallel collectors
            |
      NormaliserAgent                               <- cleans & dedupes
            |
      AnomalyDetector                               <- flags outliers
            |
      AgenticSummariser                             <- Claude investigates, writes digest
"""

import os
import schedule
import time
from concurrent.futures import ThreadPoolExecutor, as_completed

import db
from config import SCHEDULE_INTERVAL_HOURS, DB_PATH

from agents.petrol_collector import PetrolCollector
from agents.mandi_market_collector import MandiMarketCollector
from agents.retail_collector import RetailCollector
from agents.normaliser import NormaliserAgent
from agents.anomaly_detector import AnomalyDetector
from agents.agentic_summariser import AgenticSummariser


def run_collectors_parallel():
    """Run all collector agents in parallel, merge results."""
    collectors = [PetrolCollector(), MandiMarketCollector(), RetailCollector()]
    all_results = []
    futures_feed = {c.name: c.feeds_pipeline for c in collectors}

    with ThreadPoolExecutor(max_workers=len(collectors)) as pool:
        futures = {pool.submit(c.execute): c.name for c in collectors}
        for future in as_completed(futures):
            name = futures[future]
            results = future.result()
            if not futures_feed[name]:
                continue            # stores its own data; nothing to pass downstream
            print(f"  [{name}] returned {len(results)} readings")
            all_results.extend(results)

    return all_results


def run_pipeline(summarise=True):
    print("\n>>> Starting BhaavSpy pipeline run...")

    # Stage 1: Collect (parallel)
    print("\n[Stage 1] Collecting prices...")
    raw_readings = run_collectors_parallel()
    print(f"  Total raw readings: {len(raw_readings)}")

    # Stage 2: Normalise
    print("\n[Stage 2] Normalising...")
    clean_readings = NormaliserAgent().execute(input_data=raw_readings)

    # Stage 3: Detect anomalies
    print("\n[Stage 3] Detecting anomalies...")
    anomalies = AnomalyDetector().execute(input_data=clean_readings)
    print(f"  Anomalies found: {len(anomalies)}")

    # Stage 4: Summarise (skipped by --no-digest: no Claude call, no cost)
    if summarise:
        print("\n[Stage 4] Generating digest...")
        AgenticSummariser().execute(input_data=anomalies)
    else:
        print("\n[Stage 4] Skipped (--no-digest)")

    print(">>> Pipeline complete.\n")


if __name__ == "__main__":
    import sys

    os.makedirs(os.path.dirname(DB_PATH) or ".", exist_ok=True)
    db.init_db()

    summarise = "--no-digest" not in sys.argv

    # Run once immediately
    run_pipeline(summarise=summarise)

    # --once: used by CI (GitHub Actions does the scheduling) — run and exit
    if "--once" in sys.argv:
        sys.exit(0)

    # Then on schedule
    schedule.every(SCHEDULE_INTERVAL_HOURS).hours.do(run_pipeline, summarise=summarise)
    print(f"Scheduler running — next run in {SCHEDULE_INTERVAL_HOURS} hours. Ctrl+C to stop.\n")

    while True:
        schedule.run_pending()
        time.sleep(60)
