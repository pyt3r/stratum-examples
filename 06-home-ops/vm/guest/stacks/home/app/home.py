"""Home operations dashboard. Standard library only."""

from __future__ import annotations

import json
import os
import sqlite3
import threading
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

DATA = Path(os.environ.get("HOME_DATA", "/data"))
HOST = os.environ.get("HOME_HOST", "0.0.0.0")
PORT = int(os.environ.get("HOME_PORT", "8080"))
SENSORS_URL = os.environ.get("SENSORS_URL", "http://sensors:8080").rstrip("/")
KOMODO_URL = os.environ.get("KOMODO_URL", "http://tailscale:9120").rstrip("/")
DOZZLE_URL = os.environ.get("DOZZLE_URL", "http://tailscale:8080/dozzle/")
ROOT = Path(__file__).resolve().parent
DB_PATH = DATA / "home.db"

ACTIONS = (
    ("home-status", "Check the dashboard, sensors, and guest services."),
    ("home-restart-sensors", "Restart the sensors container."),
    ("home-redeploy", "Redeploy the home stack from the compose file on this guest."),
)

_lock = threading.Lock()
_stop = threading.Event()
_last_sensors = None


def utc_now():
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def connect():
    DATA.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn


def init_db(conn):
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            at TEXT NOT NULL,
            kind TEXT NOT NULL,
            detail TEXT NOT NULL
        );
        """
    )
    conn.commit()


def add_event(conn, kind, detail):
    conn.execute(
        "INSERT INTO events (at, kind, detail) VALUES (?, ?, ?)",
        (utc_now(), kind, detail),
    )
    conn.commit()
    print(f"{kind}: {detail}", flush=True)


def events(conn, limit=40):
    return [dict(row) for row in conn.execute("SELECT * FROM events ORDER BY id DESC LIMIT ?", (limit,))]


def fetch_json(url, timeout=2):
    try:
        with urllib.request.urlopen(url, timeout=timeout) as response:
            body = response.read()
            payload = json.loads(body.decode() or "{}") if body else {}
            return True, response.status, payload
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, ValueError):
        return False, 0, {}


def fetch_up(url, timeout=2):
    try:
        with urllib.request.urlopen(url, timeout=timeout) as response:
            return 200 <= response.status < 500
    except urllib.error.HTTPError as exc:
        return 400 <= exc.code < 500
    except (urllib.error.URLError, TimeoutError):
        return False


def service_checks():
    sensors_ok, _status, readings = fetch_json(SENSORS_URL + "/api/readings")
    return {
        "sensors": {
            "ok": sensors_ok,
            "live": True,
            "detail": "simulated house readings" if sensors_ok else "sensors did not answer",
            "readings": readings if sensors_ok else {},
        },
        "komodo": {
            "ok": fetch_up(KOMODO_URL + "/"),
            "live": True,
            "detail": "Komodo HTTP check",
        },
        "dozzle": {
            "ok": fetch_up(DOZZLE_URL),
            "live": True,
            "detail": "Dozzle HTTP check",
        },
    }


def overview(conn):
    checks = service_checks()
    readings = checks["sensors"]["readings"]
    healthy = []
    broken = []
    attention = []
    if checks["sensors"]["ok"]:
        healthy.append("Sensors are answering.")
        if readings.get("leak") == "wet":
            attention.append("Water leak sensor is wet.")
        if readings.get("door") == "open":
            attention.append("A door is open.")
        if readings.get("alarm") == "attention":
            attention.append("The alarm wants a look.")
        if readings.get("hvac_mode"):
            healthy.append(
                f"HVAC is in {readings['hvac_mode']} at {readings.get('hvac_c', 0):.1f} C."
            )
    else:
        broken.append("Sensors are down.")
    for name in ("komodo", "dozzle"):
        if checks[name]["ok"]:
            healthy.append(f"{name.capitalize()} answered.")
        else:
            broken.append(f"{name.capitalize()} did not answer.")
    reminders = [
        "Replace the HVAC filter this month.",
        "Test the leak sensor battery.",
        "Check the front-door sensor alignment.",
    ]
    return {
        "house": "simulated",
        "services": "live",
        "healthy": healthy,
        "broken": broken,
        "attention": attention,
        "reminders": reminders,
        "readings": readings,
        "events": events(conn),
    }


def watch_loop(conn):
    global _last_sensors
    while not _stop.wait(3):
        checks = service_checks()
        sensors_ok = checks["sensors"]["ok"]
        with _lock:
            if _last_sensors is None:
                add_event(conn, "start", "dashboard started")
            elif _last_sensors and not sensors_ok:
                add_event(conn, "down", "sensors stopped answering")
            elif not _last_sensors and sensors_ok:
                add_event(conn, "up", "sensors answered again")
            readings = checks["sensors"]["readings"]
            if sensors_ok and readings.get("leak") == "wet":
                last = conn.execute(
                    "SELECT kind, detail FROM events ORDER BY id DESC LIMIT 1"
                ).fetchone()
                if not last or last["detail"] != "water leak sensor is wet":
                    add_event(conn, "attention", "water leak sensor is wet")
            _last_sensors = sensors_ok


class Handler(BaseHTTPRequestHandler):
    conn = None

    def log_message(self, format, *args):
        print("%s - %s" % (self.address_string(), format % args), flush=True)

    def _send(self, code, body, content_type):
        payload = body if isinstance(body, bytes) else body.encode()
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(payload)

    def _json(self, code, payload):
        self._send(code, json.dumps(payload), "application/json")

    def do_GET(self):
        path = urlparse(self.path).path
        if path == "/health":
            self._json(200, {"status": "ok"})
            return
        if path in {"/", "/index.html"}:
            self._send(200, (ROOT / "index.html").read_text(), "text/html; charset=utf-8")
            return
        if path == "/api/overview":
            with _lock:
                self._json(200, overview(self.conn))
            return
        if path == "/api/services":
            self._json(200, {"live": True, "checks": service_checks()})
            return
        if path == "/api/events":
            with _lock:
                self._json(200, {"events": events(self.conn, limit=200)})
            return
        if path == "/api/actions":
            self._json(
                200,
                {
                    "komodo": "/",
                    "actions": [{"name": name, "detail": detail} for name, detail in ACTIONS],
                },
            )
            return
        self._json(404, {"error": "not found"})


def main():
    conn = connect()
    init_db(conn)
    Handler.conn = conn
    worker = threading.Thread(target=watch_loop, args=(conn,), daemon=True)
    worker.start()
    server = ThreadingHTTPServer((HOST, PORT), Handler)
    print(f"home listening on {HOST}:{PORT}", flush=True)
    try:
        server.serve_forever()
    finally:
        _stop.set()
        server.server_close()
        conn.close()


if __name__ == "__main__":
    main()
