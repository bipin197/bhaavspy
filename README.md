# BhaavSpy — Hyperlocal Price Anomaly Detector

BhaavSpy tracks prices in eight Indian cities, flags unusual movements, and
publishes a dashboard with a short plain-English digest of what changed.

**Live dashboard:** https://bhaavspy.evliea.com/

It tracks:

- **Petrol and diesel** pump prices, from mypetrolprice.com.
- **Mandi (wholesale market) prices** from the government's data.gov.in API:
  city-by-city readings for onion, tomato, potato, rice, wheat, tur / moong /
  urad / chana dal, banana, apple and orange, plus every market and commodity in
  the feed (about 270 commodities) for browsing.
- **Retail (shop) prices** of 17 staples (rice, wheat, atta, five dals, onion,
  potato, tomato, banana, sugar, milk, mustard and sunflower oil, salt) from the
  Department of Consumer Affairs' daily price reports, read through the
  [cpi.reclaimchennai.city](https://cpi.reclaimchennai.city/) API.
- **All-India average retail prices** for the same 17 staples, read from the
  department's [Price Monitoring System](https://fcainfoweb.nic.in/) home page
  and shown beside each city's retail price.

Cities: Hyderabad, Mumbai, Delhi, Bengaluru, Chennai, Kolkata, Pune, Ahmedabad.

## How it works

```
 PetrolCollector ───────┐
 MandiMarketCollector ──┼─► NormaliserAgent ─► AnomalyDetector ─► AgenticSummariser ─► publish.py
 RetailCollector ───────┘    (clean, dedupe)    (flag outliers)    (model + tools)      (static page)
   (parallel)
```

1. **Collect.** The collectors run in parallel and store readings in SQLite.
   The mandi collector downloads the whole day's feed once, stores every market
   row, and derives one reading per tracked city and commodity (the median modal
   price of that city's markets, converted from ₹/quintal to ₹/kg). The retail
   collector takes each city's most recent DCA report from the last 3 days.
2. **Normalise.** Drops incomplete records, unknown units, implausible prices
   (for example fuel outside ₹50–150 per litre) and duplicates within a run.
3. **Detect anomalies.** A price is flagged if either:
   - **Outlier:** it is 2+ standard deviations from the 14-day average across
     all cities, or
   - **Spike:** it moved 20%+ against the same city's reading from about 24 hours ago.

   The current run's readings are excluded from the baseline, and nothing is
   flagged until an item has at least 3 earlier readings. An item already
   flagged is not flagged again while its price is unchanged (within 1%), and
   never more than once in 24 hours, so a city that is always dearer than the
   rest does not repeat on every run.
4. **Summarise.** A language model receives the anomalies and two tools, decides
   what to look into, and writes a 4–6 sentence digest (see below).
5. **Publish.** `publish.py` embeds a snapshot of the database into the
   dashboard page and writes `site/index.html`.

### The digest agent

Only the summarising step is agentic; collection, cleaning and detection are a
fixed pipeline. The model runs a tool-use loop of at most 8 steps with:

- `get_price_history(commodity, city)`: is this a one-off or a trend?
- `compare_cities(commodity)`: is one city the outlier, or did every city move?

It has no web access, so it is instructed never to present a cause as fact.
When there are no new anomalies, no model call is made.

**The model is a setting, not code** (`agents/llm.py`):

| Setting | Values |
|---|---|
| `BHAAVSPY_PROVIDER` | `anthropic` (default: Claude via `ANTHROPIC_API_KEY`, or Claude on Microsoft Foundry when `ANTHROPIC_FOUNDRY_RESOURCE` and `ANTHROPIC_FOUNDRY_API_KEY` are set) or `openai` (any OpenAI-compatible Chat Completions endpoint) |
| `BHAAVSPY_MODEL` | Model ID, or the deployment name on Azure (defaults: `claude-sonnet-5-5` / `gpt-4.1-mini`) |
| `BHAAVSPY_BASE_URL` | `openai` only, e.g. `https://<resource>.openai.azure.com/openai/v1`, `https://openrouter.ai/api/v1`, `https://api.openai.com/v1` |
| `BHAAVSPY_API_KEY` | `openai` only: the key for that endpoint |

Set them in `.env` locally. In GitHub Actions, store the key as a repository
secret and the others as repository variables. The prompt and tools were written
for Claude; other models with tool calling work, but their writing differs.

## Dashboard

The same page (`dashboard/index.html`, no external dependencies) is served live
by `dashboard.py` and published as a static snapshot by `publish.py`.

**Overview tab**

- **Collection status:** time since the last collection, fuel and mandi coverage,
  anomalies in the last 24 hours, rows stored.
- **Prices in a city:** pick a city to see one card per item (picture, price,
  change since the previous reading), in three sections: fuel, wholesale
  (mandi) and retail (shop) prices. Clicking a card charts that item.
- **Trends:** one line per city for the selected item and time range, with a
  hover tooltip, per-city show/hide and a table view. On wide screens it sits
  beside the city cards.
- **Latest digest**, **Latest prices** (item × city grid, with Fuel /
  Wholesale / Retail tabs) and **Anomalies**
  (last 7 days, repeats merged with a count).

**Mandi prices tab:** every market in the feed, with commodity / state / market
filters, a sortable and paginated table (min, modal and max price in ₹/quintal
and the change since that market's previous recorded date), a "where it sells
highest / lowest" ranking for one commodity, and CSV download.

The static page needs no server: charts, filters and tooltips run in the
browser from the embedded data, which is escaped so that text from data sources
or the model cannot inject script. The local server listens on localhost only,
opens the database read-only and rejects requests without the dashboard's header.

## Data sources and their limits

- **data.gov.in** publishes only the current day's mandi prices, filling in
  through the day and resetting after midnight IST; a day that is not collected
  cannot be fetched later. It does not accept connections from GitHub Actions or
  AWS servers, so mandi prices are collected on a machine with a residential
  connection (see [DEPLOY.md](DEPLOY.md)).
- **Coverage is uneven.** Not every city reports every commodity every day; dal
  and fruit are reported by only a few cities, and Chennai has no matching
  district in the feed.
- **mypetrolprice.com** is scraped by reading the price sentence on each city's
  page. If its wording or city IDs change, the city is skipped with a warning.
- **DCA retail prices** are published once a day, for the previous day, and
  centres skip some days (Kolkata often misses weekends), so a city's retail
  reading can be one to three days old. The DCA's own report page needs a
  CAPTCHA, so they are read from cpi.reclaimchennai.city, an independent project
  that republishes the reports daily; if it stops, retail readings stop. Retail
  items are named "… (retail)" so their anomaly baseline stays separate from the
  wholesale mandi reading of the same food.
- **Prices are wholesale** for food in the mandi feed, retail for the DCA items
  and for fuel.

## Database

SQLite, one file at `data/bhaavspy.db`, created on first run.

| Table | Holds |
|-------|-------|
| `price_readings` | Every tracked reading: city, item, price, unit, source, time |
| `anomalies` | Flagged prices with the average, z-score, 24-hour change and reason |
| `digests` | Each digest and the anomaly IDs it covers |
| `national_retail` | All-India average retail price per item and date |
| `mandi_prices` | Every market price from data.gov.in: state, district, market, commodity, variety, grade, min/modal/max (₹/quintal), arrival date; one row per market, item and date |

## Running locally

```bash
pip install -r requirements.txt

# .env
#   DATA_GOV_API_KEY=...        # free key from data.gov.in
#   ANTHROPIC_API_KEY=...       # or the BHAAVSPY_* settings for another model

python scheduler.py --once              # run the pipeline once
python scheduler.py --once --no-digest  # collect and detect only, no model call
python scheduler.py                     # run now, then every 6 hours
python publish.py                       # build site/index.html
python dashboard.py                     # live dashboard at http://127.0.0.1:8765
```

`./run_local.sh` wraps these: it creates the virtual environment, runs once and
opens the page (`--loop` repeats every 6 hours, `--dashboard` starts the live
dashboard).

## Project structure

```
├── config.py                    # cities, tracked items, thresholds, settings from .env
├── db.py                        # SQLite schema and helpers
├── scheduler.py                 # runs the pipeline (--once, --no-digest)
├── dashdata.py                  # builds the dashboard's data from the database
├── dashboard.py                 # live local dashboard server
├── dashboard/index.html         # the dashboard page
├── publish.py                   # static snapshot -> site/index.html
├── retail_collect.py            # all-India retail averages (runs on the collector machine)
├── mandi_export.py              # collect mandi prices into a JSON bundle
├── import_mandi.py              # merge a bundle into the database
├── run_local.sh                 # one-command local setup and run
├── agents/
│   ├── base_agent.py            # logging, timing, error handling
│   ├── http_util.py             # shared HTTP session with retries and timeouts
│   ├── petrol_collector.py      # petrol and diesel prices
│   ├── mandi_market_collector.py # all mandi markets + per-city readings
│   ├── retail_collector.py      # DCA retail prices (via cpi.reclaimchennai.city)
│   ├── normaliser.py            # cleaning and validation
│   ├── anomaly_detector.py      # outlier and spike detection
│   ├── agentic_summariser.py    # the digest agent
│   ├── llm.py                   # model connector (Anthropic or OpenAI-compatible)
│   └── summariser.py            # earlier single-call summariser (not used)
├── scripts/
│   ├── mac_collect.sh           # collect mandi prices and hand them to the workflow
│   ├── schedule_macos.sh        # run mac_collect.sh automatically (launchd)
│   └── github_setup.sh          # create the repo, secrets and Pages, start a run
└── .github/workflows/run.yml    # the scheduled pipeline
```

## Deployment

The pipeline runs on GitHub Actions and publishes to GitHub Pages; the database
is kept as a file on a GitHub Release. No server or cloud account is needed.
See [DEPLOY.md](DEPLOY.md).

## Limitations and ideas

- **No push notifications** (email, Telegram, WhatsApp) yet; the dashboard is
  the only output.
- **Gaps in mandi history** whenever the collecting machine is off for a whole day.
- **Short history.** Trends and anomaly detection improve as data accumulates;
  diesel, dals and fruit were added later than petrol and vegetables.
- **City matching** for mandi prices uses the district name, so a city's
  readings depend on how its district is named in the feed.
