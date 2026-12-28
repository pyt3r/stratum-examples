"""Cold-chain control tower. Standard library only."""

from __future__ import annotations

import json
import os
import sqlite3
import threading
import time
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

DATA = Path(os.environ.get("TOWER_DATA", "/data"))
HOST = os.environ.get("TOWER_HOST", "0.0.0.0")
PORT = int(os.environ.get("TOWER_PORT", "8080"))
ROOT = Path(__file__).resolve().parent
DB_PATH = DATA / "tower.db"

SHIPMENTS = (
    ("VX-104", "vaccines", "Reno depot", -20.0, 2.0),
    ("TN-218", "tuna", "Pier 4", -18.0, 2.0),
    ("GL-330", "gelato", "Market Street", -14.0, 1.5),
)

_lock = threading.Lock()
_stop = threading.Event()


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
        CREATE TABLE IF NOT EXISTS shipments (
            id TEXT PRIMARY KEY,
            cargo TEXT NOT NULL,
            site TEXT NOT NULL,
            setpoint REAL NOT NULL,
            tolerance REAL NOT NULL,
            temperature REAL NOT NULL,
            status TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            at TEXT NOT NULL,
            shipment_id TEXT NOT NULL,
            kind TEXT NOT NULL,
            detail TEXT NOT NULL
        );
        """
    )
    for shipment_id, cargo, site, setpoint, tolerance in SHIPMENTS:
        conn.execute(
            """
            INSERT OR IGNORE INTO shipments
            (id, cargo, site, setpoint, tolerance, temperature, status)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (shipment_id, cargo, site, setpoint, tolerance, setpoint, "ok"),
        )
    conn.commit()


def add_event(conn, shipment_id, kind, detail):
    conn.execute(
        "INSERT INTO events (at, shipment_id, kind, detail) VALUES (?, ?, ?, ?)",
        (utc_now(), shipment_id, kind, detail),
    )
    print(f"{kind} {shipment_id}: {detail}", flush=True)


def snapshot(conn):
    shipments = [dict(row) for row in conn.execute("SELECT * FROM shipments ORDER BY id")]
    events = [
        dict(row)
        for row in conn.execute("SELECT * FROM events ORDER BY id DESC LIMIT 40")
    ]
    return {"shipments": shipments, "events": events}


def drift_once(conn):
    changed = False
    for row in conn.execute("SELECT * FROM shipments"):
        if row["status"] == "rerouted":
            temperature = row["setpoint"]
        else:
            delta = 0.35 if row["id"] != "GL-330" else 0.55
            temperature = round(row["temperature"] + delta, 2)
        status = row["status"]
        limit = row["setpoint"] + row["tolerance"]
        if status == "ok" and temperature > limit:
            status = "alarm"
            add_event(
                conn,
                row["id"],
                "alarm",
                f"{row['cargo']} at {temperature:.1f} C, limit {limit:.1f} C",
            )
            changed = True
        conn.execute(
            "UPDATE shipments SET temperature = ?, status = ? WHERE id = ?",
            (temperature, status, row["id"]),
        )
    conn.commit()
    return changed


def acknowledge(conn, shipment_id):
    row = conn.execute("SELECT * FROM shipments WHERE id = ?", (shipment_id,)).fetchone()
    if row is None:
        return False
    conn.execute(
        "UPDATE shipments SET status = ?, temperature = ? WHERE id = ?",
        ("ok", row["setpoint"], shipment_id),
    )
    add_event(conn, shipment_id, "ack", "operator acknowledged the alarm")
    conn.commit()
    return True


def reroute(conn, shipment_id):
    row = conn.execute("SELECT * FROM shipments WHERE id = ?", (shipment_id,)).fetchone()
    if row is None:
        return False
    conn.execute(
        "UPDATE shipments SET status = ?, site = ?, temperature = ? WHERE id = ?",
        ("rerouted", "backup reefer", row["setpoint"], shipment_id),
    )
    add_event(conn, shipment_id, "reroute", "moved onto the backup reefer")
    conn.commit()
    return True


def drift_loop(conn):
    while not _stop.wait(4):
        with _lock:
            drift_once(conn)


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
        if path == "/api/state":
            with _lock:
                self._json(200, snapshot(self.conn))
            return
        self._json(404, {"error": "not found"})

    def do_POST(self):
        parsed = urlparse(self.path)
        path = parsed.path
        shipment_id = (parse_qs(parsed.query).get("id") or [""])[0]
        if path == "/api/ack":
            with _lock:
                ok = acknowledge(self.conn, shipment_id)
            self._json(200 if ok else 404, {"ok": ok})
            return
        if path == "/api/reroute":
            with _lock:
                ok = reroute(self.conn, shipment_id)
            self._json(200 if ok else 404, {"ok": ok})
            return
        if path == "/crash":
            print("crash requested", flush=True)
            self._json(200, {"ok": True})
            threading.Thread(target=_crash, daemon=True).start()
            return
        self._json(404, {"error": "not found"})


def _crash():
    time.sleep(0.2)
    os._exit(1)


def main():
    conn = connect()
    init_db(conn)
    Handler.conn = conn
    worker = threading.Thread(target=drift_loop, args=(conn,), daemon=True)
    worker.start()
    server = ThreadingHTTPServer((HOST, PORT), Handler)
    print(f"tower listening on {HOST}:{PORT}", flush=True)
    try:
        server.serve_forever()
    finally:
        _stop.set()
        server.server_close()
        conn.close()


if __name__ == "__main__":
    main()
