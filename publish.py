"""
Build the static dashboard: site/index.html

Takes the same dashboard page used locally (dashboard/index.html) and embeds a
snapshot of the database in it, so it works from any static host (such as
GitHub Pages) with no server. Charts, filters, tooltips and the table view all
run in the browser from the embedded data.

Usage: python publish.py [--db PATH] [--out DIR]
"""
import argparse
import json
import os

from config import DB_PATH
from dashdata import build_static_payload

TEMPLATE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "dashboard", "index.html")
MARKER = "<script>\n\"use strict\";"


def embed(payload):
    """JSON safe to put inside a <script> tag. The data includes text from the
    web and from Claude, so '<' is escaped to stop any '</script>' breaking out."""
    return (json.dumps(payload, ensure_ascii=True, separators=(",", ":"))
            .replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026"))


def build_html(db_path):
    with open(TEMPLATE, encoding="utf-8") as f:
        page = f.read()
    if page.count(MARKER) != 1:
        raise SystemExit("dashboard/index.html: could not find the script start to embed data before.")
    data_tag = f"<script>window.__BHAAVSPY__={embed(build_static_payload(db_path))};</script>\n"
    return page.replace(MARKER, data_tag + MARKER)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default=DB_PATH)
    ap.add_argument("--out", default="site")
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    path = os.path.join(a.out, "index.html")
    with open(path, "w", encoding="utf-8") as f:
        f.write(build_html(a.db))
    print(f"Wrote {path} ({os.path.getsize(path) // 1024} KB)")
