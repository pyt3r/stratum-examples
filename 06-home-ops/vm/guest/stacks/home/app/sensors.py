"""Simulated house sensors. Standard library only."""

from __future__ import annotations

import json
import os
import threading
import time
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse

HOST = os.environ.get("SENSORS_HOST", "0.0.0.0")
PORT = int(os.environ.get("SENSORS_PORT", "8080"))

_lock = threading.Lock()
_stop = threading.Event()
_state = {
    "hvac_c": 21.0,
    "hvac_setpoint_c": 20.5,
    "hvac_mode": "heat",
    "leak": "dry",
    "door": "closed",
    "alarm": "armed",
    "updated": "",
}


def utc_now():
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def snapshot():
    with _lock:
        payload = dict(_state)
    payload["simulated"] = True
    return payload


def tick():
    with _lock:
        drift = 0.15 if _state["hvac_mode"] == "heat" else -0.1
        _state["hvac_c"] = round(_state["hvac_c"] + drift, 2)
        if _state["hvac_c"] > _state["hvac_setpoint_c"] + 1.2:
            _state["hvac_mode"] = "cool"
        elif _state["hvac_c"] < _state["hvac_setpoint_c"] - 1.2:
            _state["hvac_mode"] = "heat"
        second = int(time.time()) % 40
        _state["door"] = "open" if second < 4 else "closed"
        _state["leak"] = "wet" if 18 <= second <= 20 else "dry"
        if _state["leak"] == "wet" or _state["door"] == "open":
            _state["alarm"] = "attention"
        else:
            _state["alarm"] = "armed"
        _state["updated"] = utc_now()


def loop():
    tick()
    while not _stop.wait(3):
        tick()


class Handler(BaseHTTPRequestHandler):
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
            self._json(200, {"status": "ok", "simulated": True})
            return
        if path == "/api/readings":
            self._json(200, snapshot())
            return
        self._json(404, {"error": "not found"})

    def do_POST(self):
        path = urlparse(self.path).path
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
    worker = threading.Thread(target=loop, daemon=True)
    worker.start()
    server = ThreadingHTTPServer((HOST, PORT), Handler)
    print(f"sensors listening on {HOST}:{PORT}", flush=True)
    try:
        server.serve_forever()
    finally:
        _stop.set()
        server.server_close()


if __name__ == "__main__":
    main()
