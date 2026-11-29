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

# Retail (shop) prices from the Department of Consumer Affairs, via the
# cpi.reclaimchennai.city API. name shown in the app -> (commodity name in that
# API, unit). Names carry "(retail)" so their anomaly baseline never mixes with
# the mandi (wholesale) reading of the same food.
RETAIL_COMMODITIES = {
    "Rice (retail)": ("Rice", "per_kg"),
    "Wheat (retail)": ("Wheat", "per_kg"),
    "Atta (retail)": ("Atta (Wheat)", "per_kg"),
    "Tur Dal (retail)": ("Tur/Arhar Dal", "per_kg"),
    "Moong Dal (retail)": ("Moong Dal", "per_kg"),
    "Urad Dal (retail)": ("Urad Dal", "per_kg"),
    "Chana Dal (retail)": ("Gram Dal", "per_kg"),
    "Masoor Dal (retail)": ("Masoor Dal", "per_kg"),
    "Onion (retail)": ("Onion", "per_kg"),
    "Potato (retail)": ("Potato", "per_kg"),
    "Tomato (retail)": ("Tomato", "per_kg"),
    "Banana (retail)": ("Banana", "per_kg"),
    "Sugar (retail)": ("Sugar", "per_kg"),
    "Milk (retail)": ("Milk @", "per_litre"),
    "Mustard Oil (retail)": ("Mustard Oil (Packed)", "per_litre"),
    "Sunflower Oil (retail)": ("Sunflower Oil (Packed)", "per_litre"),
    "Salt (retail)": ("Salt Pack (Iodised)", "per_kg"),
}

# A city's retail report older than this many days is not used (centres skip
# weekends and holidays, so the latest report can be a day or two old).
RETAIL_MAX_AGE_DAYS = 3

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
