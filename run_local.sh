#!/usr/bin/env bash
# Run BhaavSpy locally: set up, run the pipeline once, build the page, open it.
#
# Usage:
#   ./run_local.sh            run once, build the page, open it in a browser
#   ./run_local.sh --loop     run now, then every 6 hours (Ctrl+C to stop)
#   ./run_local.sh --no-open  run once and build the page, but don't open it
#   ./run_local.sh --dashboard  start the live dashboard at http://127.0.0.1:8765
set -euo pipefail

cd "$(dirname "$0")"

MODE="once"
OPEN=1
for arg in "$@"; do
  case "$arg" in
    --loop)    MODE="loop" ;;
    --dashboard) MODE="dashboard" ;;
    --no-open) OPEN=0 ;;
    -h|--help) sed -n '2,9p' "$0"; exit 0 ;;
    *) echo "Unknown option: $arg (try --help)"; exit 1 ;;
  esac
done

# 1. Python virtual environment (created once, reused after)
if [ ! -d .venv ]; then
  echo ">>> Creating virtual environment..."
  python3 -m venv .venv
fi
# shellcheck disable=SC1091
source .venv/bin/activate

# 2. Dependencies (quiet; only reinstalls when requirements.txt changes)
if [ ! -f .venv/.deps-installed ] || [ requirements.txt -nt .venv/.deps-installed ]; then
  echo ">>> Installing dependencies..."
  pip install -q -r requirements.txt
  touch .venv/.deps-installed
fi

# Dashboard only reads the database, so it needs no API keys.
if [ "$MODE" = "dashboard" ]; then
  mkdir -p data
  if [ "$OPEN" = "1" ] && command -v open >/dev/null 2>&1; then
    (sleep 1.5 && open "http://127.0.0.1:8765") &
  fi
  exec python dashboard.py
fi

# 3. API keys
if [ ! -f .env ]; then
  cat > .env <<'EOF'
ANTHROPIC_API_KEY=
DATA_GOV_API_KEY=
EOF
  echo "Created .env — fill in ANTHROPIC_API_KEY and DATA_GOV_API_KEY, then run again."
  exit 1
fi
if ! grep -Eq '^ANTHROPIC_API_KEY=.+' .env; then
  echo "ANTHROPIC_API_KEY is empty in .env — add it, then run again."
  exit 1
fi
if ! grep -Eq '^DATA_GOV_API_KEY=.+' .env; then
  echo "Warning: DATA_GOV_API_KEY is empty in .env — mandi prices will fail."
fi

# 4. Run
if [ "$MODE" = "loop" ]; then
  python scheduler.py
  exit 0
fi

python scheduler.py --once
python publish.py

PAGE="$PWD/site/index.html"
echo ">>> Page ready: $PAGE"
if [ "$OPEN" = "1" ]; then
  if command -v open >/dev/null 2>&1; then
    open "$PAGE"                      # macOS
  elif command -v xdg-open >/dev/null 2>&1; then
    xdg-open "$PAGE"                  # Linux
  fi
fi
