#!/usr/bin/env bash
# Publish BhaavSpy to a GitHub repo, store the API keys as secrets, switch on
# GitHub Pages and start the first run. Safe to re-run.
#
#   scripts/github_setup.sh [owner/repo] [--yes]      (default repo: <your login>/bhaavspy)
#
# Needs: the GitHub CLI logged in (gh auth login) and both keys in .env.
# Key values go to GitHub's encrypted secret store and are never printed.
set -euo pipefail
cd "$(dirname "$0")/.."

REPO=""; YES=0
for a in "$@"; do case "$a" in --yes) YES=1;; */*) REPO="$a";; *) echo "Unknown argument: $a"; exit 1;; esac; done
gh auth status >/dev/null 2>&1 || { echo "Run 'gh auth login' first."; exit 1; }
[ -n "$REPO" ] || REPO="$(gh api user -q .login)/bhaavspy"
[ -f .env ] || { echo ".env not found."; exit 1; }

envval() { grep -E "^$1=" .env | head -1 | cut -d= -f2- | tr -d "\"'"; }
ANTHROPIC_API_KEY="$(envval ANTHROPIC_API_KEY)"; DATA_GOV_API_KEY="$(envval DATA_GOV_API_KEY)"
[ -n "$ANTHROPIC_API_KEY" ] || { echo "ANTHROPIC_API_KEY is empty in .env"; exit 1; }
[ -n "$DATA_GOV_API_KEY" ]  || { echo "DATA_GOV_API_KEY is empty in .env"; exit 1; }

# Safety: never publish secrets, the database or the virtualenv.
grep -qx '\.env' .gitignore && grep -qx '\.venv/' .gitignore && grep -qx 'data/' .gitignore \
  || { echo ".gitignore must exclude .env, .venv/ and data/ — aborting."; exit 1; }

echo "Repository : $REPO  (public: GitHub Pages is free only for public repos)"
echo "Will:  1) commit this project   2) create the repo if needed and push"
echo "       3) set secrets ANTHROPIC_API_KEY and DATA_GOV_API_KEY"
echo "       4) switch on GitHub Pages   5) start the first workflow run"
if [ "$YES" != "1" ]; then read -r -p "Continue? [y/N] " ans; [[ "$ans" =~ ^[Yy]$ ]] || { echo "Cancelled."; exit 0; }; fi

# 1) local commit
[ -d .git ] || git init -q -b main
git config user.name >/dev/null || { echo "Set your git identity first: git config --global user.name \"Your Name\""; exit 1; }
git add -A
git diff --cached --quiet || git commit -q -m "BhaavSpy: price monitor, dashboard and workflow"
if git ls-files | grep -Eq '(^|/)\.env$|\.db$'; then echo "A secret or database file is tracked — aborting."; exit 1; fi

# 2) repo + push
if gh repo view "$REPO" >/dev/null 2>&1; then
  git remote get-url origin >/dev/null 2>&1 || git remote add origin "https://github.com/$REPO.git"
  git push -u origin main
else
  gh repo create "$REPO" --public --source=. --remote=origin --push
fi

# 3) secrets
printf '%s' "$ANTHROPIC_API_KEY" | gh secret set ANTHROPIC_API_KEY -R "$REPO"
printf '%s' "$DATA_GOV_API_KEY"  | gh secret set DATA_GOV_API_KEY  -R "$REPO"

# 4) GitHub Pages, deployed by the workflow
gh api "repos/$REPO/pages" >/dev/null 2>&1 || gh api -X POST "repos/$REPO/pages" -f build_type=workflow >/dev/null

# 5) first run
sleep 3
gh workflow run run.yml -R "$REPO" --ref main
echo
echo "Started. Watch it: gh run watch -R $REPO   or   https://github.com/$REPO/actions"
echo "Site (after the run): https://$(echo "$REPO" | cut -d/ -f1 | tr 'A-Z' 'a-z').github.io/$(echo "$REPO" | cut -d/ -f2)/"
