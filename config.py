import os
from dotenv import load_dotenv

load_dotenv()

ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY", "")
DATA_GOV_API_KEY = os.getenv("DATA_GOV_API_KEY", "")

# Cities to track
CITIES = [
    "Hyderabad", "Mumbai", "Delhi", "Bengaluru",
    "Chennai", "Kolkata", "Pune", "Ahmedabad",
]

# Commodities compared city by city (and checked for anomalies).
# name shown in the app -> exact commodity name(s) in the data.gov.in mandi feed.
# Dals are the milled (split) entries; only some cities report them on a given day.
MANDI_COMMODITIES = {
    "Onion": ["Onion"], "Tomato": ["Tomato"], "Potato": ["Potato"],
    "Rice": ["Rice"], "Wheat": ["Wheat"],
    "Tur Dal": ["Red gram split/Arhar dal/Tur dal"],
    "Moong Dal": ["Green Gram Dal(Moong Dal)"],
    "Urad Dal": ["Black Gram Dal(Urd Dal)"],
    "Chana Dal": ["Bengal Gram Dal(Chana Dal)"],
    "Banana": ["Banana"], "Apple": ["Apple"], "Orange": ["Orange"],
}

# Anomaly detection: flag if z-score exceeds this threshold
ANOMALY_Z_THRESHOLD = 2.0

# Flag if price changes more than this % within 24 hrs
PRICE_SPIKE_PCT = 20.0

# How many historical data points to use for rolling stats
ROLLING_WINDOW_DAYS = 14

# Schedule interval in hours
SCHEDULE_INTERVAL_HOURS = 6

# SQLite DB path
DB_PATH = os.getenv("BHAAVSPY_DB", "data/bhaavspy.db")
