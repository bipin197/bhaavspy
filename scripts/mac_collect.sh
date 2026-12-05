#!/usr/bin/env bash
# Collect mandi prices from data.gov.in on THIS machine (it blocks cloud servers)
# and publish them to the private repo's `mandi-data` branch, where the GitHub
# workflow picks them up. Safe to run as often as you like.
#
#   scripts/mac_collect.sh            collect + publish now
#   scripts/mac_collect.sh --no-push  collect only (writes data/mandi-bundle.json)
#   scripts/mac_collect.sh --if-due   what the schedule runs: do nothing unless at least
#                                     6 hours have passed since the last successful collection
set -uo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"; cd "$ROOT"
export PATH="/opt/homebrew/bin:/usr/local/bin:$PATH"
PY="$ROOT/.venv/bin/python"; BUNDLE="$ROOT/data/mandi-bundle.json"; HASHFILE="$ROOT/data/.last-pushed-hash"
LASTRUN="$ROOT/data/.last-collected"; MIN_GAP=$((6*3600))
log() { echo "$(date '+%Y-%m-%d %H:%M:%S') $*"; }
mkdir -p data

NOPUSH=0; DUE=0
for a in "$@"; do case "$a" in --no-push) NOPUSH=1;; --if-due) DUE=1;; esac; done
if [ "$DUE" = 1 ] && [ -f "$LASTRUN" ]; then
  AGE=$(( $(date +%s) - $(cat "$LASTRUN") ))
  if [ "$AGE" -lt "$MIN_GAP" ]; then log "last collection was $((AGE/60)) min ago (< 6 h) — nothing to do"; exit 0; fi
fi

[ -x "$PY" ] || { log "No .venv — run ./run_local.sh once first."; exit 1; }
set -a; [ -f .env ] && . ./.env; set +a
# owner/name of the GitHub repo, from this checkout's "origin" remote
REPO="$(git remote get-url origin 2>/dev/null | sed -E 's#^(https://github.com/|git@github.com:)##; s#\.git$##')"
export DATA_GOV_API_KEY

# All-India retail averages: stored in data/retail.db and sent to the site in the
# bundle below. A failure here does not stop the mandi collection.
"$PY" -W ignore retail_collect.py || log "retail averages not collected — will retry next run"

log "collecting from data.gov.in"
"$PY" -W ignore mandi_export.py "$BUNDLE" || { log "nothing collected (API down or Mac offline) — will retry next run"; exit 0; }
date +%s > "$LASTRUN"      # a successful collection; the 6-hour clock restarts here
[ "$NOPUSH" = 1 ] && { log "bundle ready (no push)"; exit 0; }

[ -n "${REPO:-}" ] || { log "Can't tell the GitHub repo (no 'origin' remote)"; exit 1; }
HASH="$("$PY" -c "import json;print(json.load(open('$BUNDLE'))['content_hash'])")"
if [ -f "$HASHFILE" ] && [ "$(cat "$HASHFILE")" = "$HASH" ]; then log "prices unchanged since last publish — skipping"; exit 0; fi

# Publish as a single-commit branch, force-pushed, so the repo never accumulates history.
T="$(mktemp -d)"; trap 'rm -rf "$T"' EXIT
cp "$BUNDLE" "$T/mandi.json"
(
  cd "$T"
  git init -q -b mandi-data
  git -c user.name="bhaavspy-mac" -c user.email="bhaavspy@users.noreply.github.com" add mandi.json
  git -c user.name="bhaavspy-mac" -c user.email="bhaavspy@users.noreply.github.com" commit -q -m "mandi bundle $(date -u +%FT%TZ)"
  git -c credential.helper= -c credential.helper='!gh auth git-credential' \
      push -q --force "https://github.com/$REPO.git" mandi-data
) && { echo "$HASH" > "$HASHFILE"; log "published to branch mandi-data"; } || { log "publish FAILED (is 'gh auth status' ok?)"; exit 1; }

# GitHub's own cron is often hours late or skipped, so start the cloud run now
# (no Claude digest) to get the new prices onto the site within a minute or two.
if gh workflow run run.yml -R "$REPO" --ref main -f digest=false >/dev/null 2>&1; then log "started cloud run to refresh the site"
else log "could not start the cloud run (the next scheduled run will pick the data up)"; fi
