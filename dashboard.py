"""
BhaavSpy live dashboard — a small local web app that reads the SQLite database.

    python dashboard.py                 # http://127.0.0.1:8765
    python dashboard.py --port 9000
    python dashboard.py --db path/to.db

Read-only on the database. The "Refresh now" button runs the collectors in a
subprocess (`scheduler.py --once --no-digest`) — no Claude call, so no API cost.
Binds to localhost only.
"""
import argparse
import json
import os
import subprocess
import sys
import threading
from collections import deque
from datetime import datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

ROOT = os.path.dirname(os.path.abspath(__file__))
os.chdir(ROOT)

from config import DB_PATH  # noqa: E402
from dashdata import COMMODITIES, build_payload, build_mandi_payload, iso  # noqa: E402

args = None  # set in main()


# ── "Refresh now" subprocess ────────────────────────────────────────────────
run_lock = threading.Lock()
run_state = {"running": False, "started_at": None, "finished_at": None,
             "returncode": None, "tail": []}


def _run_collectors():
    cmd = [sys.executable, "scheduler.py", "--once", "--no-digest"]
    env = dict(os.environ, BHAAVSPY_DB=os.path.abspath(args.db))
    tail = deque(maxlen=12)
    try:
        proc = subprocess.Popen(cmd, cwd=ROOT, env=env, text=True,
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        for line in proc.stdout:
            line = line.rstrip()
            if line:
                tail.append(line[-200:])
        proc.wait()
        rc = proc.returncode
    except Exception as e:  # noqa: BLE001
        tail.append(f"could not start: {e}")
        rc = -1
    with run_lock:
        run_state.update(running=False, finished_at=iso(datetime.utcnow()),
                         returncode=rc, tail=list(tail))


def start_run():
    with run_lock:
        if run_state["running"]:
            return False
        run_state.update(running=True, started_at=iso(datetime.utcnow()),
                         finished_at=None, returncode=None, tail=[])
    threading.Thread(target=_run_collectors, daemon=True).start()
    return True


# ── HTTP ─────────────────────────────────────────────────────────────────────
class Handler(BaseHTTPRequestHandler):
    server_version = "BhaavSpyDashboard"

    def log_message(self, fmt, *a):  # quiet
        pass

    def _host_ok(self):
        # Blocks DNS-rebinding: only answer requests addressed to localhost.
        host = (self.headers.get("Host") or "").split(":")[0]
        return host in ("127.0.0.1", "localhost")

    def _send(self, code, body, ctype="application/json; charset=utf-8"):
        data = body if isinstance(body, bytes) else body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if not self._host_ok():
            return self._send(403, '{"error":"forbidden"}')
        url = urlparse(self.path)
        q = parse_qs(url.query)

        if url.path in ("/", "/index.html"):
            with open(os.path.join(ROOT, "dashboard", "index.html"), "rb") as f:
                return self._send(200, f.read(), "text/html; charset=utf-8")

        if url.path == "/api/dashboard":
            commodity = q.get("commodity", ["petrol"])[0]
            if commodity not in COMMODITIES:
                return self._send(400, '{"error":"unknown commodity"}')
            try:
                days = max(1, min(30, int(q.get("days", ["7"])[0])))
            except ValueError:
                days = 7
            return self._send(200, json.dumps(build_payload(args.db, commodity, days)))

        if url.path == "/api/mandi":
            return self._send(200, json.dumps(build_mandi_payload(args.db)))

        if url.path == "/api/run-status":
            with run_lock:
                return self._send(200, json.dumps(run_state))

        self._send(404, '{"error":"not found"}')

    def do_POST(self):
        if not self._host_ok():
            return self._send(403, '{"error":"forbidden"}')
        # A cross-site form can't set a custom header, so this blocks CSRF.
        if self.headers.get("X-Requested-With") != "bhaavspy":
            return self._send(403, '{"error":"forbidden"}')
        if urlparse(self.path).path == "/api/run":
            started = start_run()
            return self._send(202 if started else 409,
                              json.dumps({"started": started}))
        self._send(404, '{"error":"not found"}')


def main():
    global args
    ap = argparse.ArgumentParser(description="BhaavSpy live dashboard")
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--db", default=os.environ.get("BHAAVSPY_DB", DB_PATH))
    args = ap.parse_args()

    server = ThreadingHTTPServer(("127.0.0.1", args.port), Handler)
    print(f"BhaavSpy dashboard: http://127.0.0.1:{args.port}   (Ctrl+C to stop)")
    print(f"Database: {os.path.abspath(args.db)}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")


if __name__ == "__main__":
    main()
