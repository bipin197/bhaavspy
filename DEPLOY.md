# Deploying BhaavSpy

Everything runs on GitHub; no server or cloud account is needed.

```
Collector machine (scripts/mac_collect.sh)        GitHub Actions (.github/workflows/run.yml)
  data.gov.in mandi prices ──► branch mandi-data ──► restore DB from release "db"
                     └── starts a run ──────────►    merge the mandi bundle
                                                    scrape petrol + diesel
                                                    detect anomalies (+ digest once a day)
                                                    build the page ─► GitHub Pages
                                                    save DB to release "db"
```

- **Site:** GitHub Pages. A custom domain works through a CNAME record pointing
  to `<owner>.github.io` plus the repository's Pages custom-domain setting. If
  Pages is switched off or the repository deleted, remove that DNS record too,
  so the subdomain cannot be claimed by someone else.
- **Database:** the file `bhaavspy.db` on the GitHub Release named `db`, replaced
  on every run. `bhaavspy.prev.db` beside it is the copy from before the latest
  run. If the release exists but cannot be downloaded, the run stops rather than
  starting an empty database.
- **Why a separate collector machine:** data.gov.in refuses connections from
  GitHub Actions and AWS servers. Mandi prices are therefore fetched on a machine
  with a residential connection and handed to the workflow through the
  `mandi-data` branch. The provided scripts target macOS.

## Setup

1. Create a GitHub repository for the project. It can be public: no keys are
   committed, and `.gitignore` excludes `.env`, `data/` and `.venv/`.
2. Add repository secrets (Settings → Secrets and variables → Actions):
   `DATA_GOV_API_KEY`, plus either `ANTHROPIC_API_KEY` or the `BHAAVSPY_*`
   model settings described in the README (`BHAAVSPY_API_KEY` as a secret, the
   rest as variables). `scripts/github_setup.sh` creates the repository, sets
   the two API-key secrets from `.env` and enables Pages.
3. Settings → Pages → Source: **GitHub Actions**.
4. Start the first run: Actions → BhaavSpy pipeline → Run workflow
   (or `gh workflow run run.yml`). It creates the `db` release.
5. On the collector machine: `scripts/schedule_macos.sh install`. It collects
   mandi prices whenever the machine is on and at least 6 hours have passed
   since the last collection, then starts a workflow run.

## Schedule

- Cron `0 0,6,12 * * *` (UTC): collect and rebuild, no model call.
- Cron `0 18 * * *` (23:30 IST): the same plus the digest.
- GitHub may start scheduled jobs late or skip them; the collector's own trigger
  after each mandi collection keeps the site current. Manual runs write a digest
  unless started with `-f digest=false`, which is what the collector uses.

## Notes

- The page and the database file are public; they contain public price data only.
- Scheduled workflows pause after 60 days without repository activity; a commit
  or a manual run re-enables them.

## Removing

- The collector schedule: `scripts/schedule_macos.sh uninstall`.
- Everything else: disable the workflow or delete the repository (and any custom
  domain DNS record, as above).
