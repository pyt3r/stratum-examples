"""Recovery notes server. Standard library only. /crash exits the process."""

from __future__ import annotations

import json
import os
import sqlite3
import threading
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

DATA = Path(os.environ.get("NOTES_DATA", "/data"))
HOST = os.environ.get("NOTES_HOST", "0.0.0.0")
PORT = int(os.environ.get("NOTES_PORT", "8080"))
ROOT = Path(__file__).resolve().parent
DB_PATH = DATA / "notes.db"

_lock = threading.Lock()


def utc_now():
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def connect():
    DATA.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn


def init_db(conn):
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS notes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL,
            body TEXT NOT NULL,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )
        """
    )
    conn.commit()


def row_note(row):
    return {
        "id": row["id"],
        "title": row["title"],
        "body": row["body"],
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


def list_notes(conn):
    rows = conn.execute("SELECT * FROM notes ORDER BY updated_at DESC, id DESC")
    return [row_note(row) for row in rows]


def get_note(conn, note_id):
    row = conn.execute("SELECT * FROM notes WHERE id = ?", (note_id,)).fetchone()
    return row_note(row) if row else None


def add_note(conn, title, body):
    now = utc_now()
    cursor = conn.execute(
        "INSERT INTO notes (title, body, created_at, updated_at) VALUES (?, ?, ?, ?)",
        (title, body, now, now),
    )
    conn.commit()
    return get_note(conn, cursor.lastrowid)


def edit_note(conn, note_id, title, body):
    now = utc_now()
    cursor = conn.execute(
        "UPDATE notes SET title = ?, body = ?, updated_at = ? WHERE id = ?",
        (title, body, now, note_id),
    )
    conn.commit()
    if cursor.rowcount == 0:
        return None
    return get_note(conn, note_id)


def delete_note(conn, note_id):
    cursor = conn.execute("DELETE FROM notes WHERE id = ?", (note_id,))
    conn.commit()
    return cursor.rowcount > 0


def parse_note_id(path):
    prefix = "/api/notes/"
    if not path.startswith(prefix):
        return None
    raw = path[len(prefix) :]
    if not raw.isdigit():
        return None
    return int(raw)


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

    def _read_json(self):
        length = int(self.headers.get("Content-Length", "0") or 0)
        raw = self.rfile.read(length) if length else b"{}"
        try:
            payload = json.loads(raw.decode() or "{}")
        except (UnicodeDecodeError, json.JSONDecodeError):
            return None
        if not isinstance(payload, dict):
            return None
        return payload

    def _note_fields(self, payload):
        title = str(payload.get("title", "")).strip()
        body = str(payload.get("body", "")).strip()
        if not title:
            return None
        return title, body

    def do_GET(self):
        path = urlparse(self.path).path
        if path == "/health":
            self._json(200, {"status": "ok"})
            return
        if path == "/crash":
            self._crash()
            return
        if path in {"/", "/index.html"}:
            self._send(200, (ROOT / "index.html").read_text(), "text/html; charset=utf-8")
            return
        if path == "/api/notes":
            with _lock:
                self._json(200, {"notes": list_notes(self.conn)})
            return
        note_id = parse_note_id(path)
        if note_id is not None:
            with _lock:
                note = get_note(self.conn, note_id)
            if note is None:
                self._json(404, {"error": "not found"})
                return
            self._json(200, note)
            return
        self._json(404, {"error": "not found"})

    def _crash(self):
        self._json(200, {"status": "crashing"})
        os._exit(1)

    def do_POST(self):
        path = urlparse(self.path).path
        if path == "/crash":
            self._crash()
            return
        if path != "/api/notes":
            self._json(404, {"error": "not found"})
            return
        payload = self._read_json()
        fields = self._note_fields(payload) if payload is not None else None
        if fields is None:
            self._json(400, {"error": "title is required"})
            return
        with _lock:
            note = add_note(self.conn, *fields)
        self._json(201, note)

    def do_PUT(self):
        note_id = parse_note_id(urlparse(self.path).path)
        if note_id is None:
            self._json(404, {"error": "not found"})
            return
        payload = self._read_json()
        fields = self._note_fields(payload) if payload is not None else None
        if fields is None:
            self._json(400, {"error": "title is required"})
            return
        with _lock:
            note = edit_note(self.conn, note_id, *fields)
        if note is None:
            self._json(404, {"error": "not found"})
            return
        self._json(200, note)

    def do_DELETE(self):
        note_id = parse_note_id(urlparse(self.path).path)
        if note_id is None:
            self._json(404, {"error": "not found"})
            return
        with _lock:
            deleted = delete_note(self.conn, note_id)
        if not deleted:
            self._json(404, {"error": "not found"})
            return
        self._json(200, {"deleted": note_id})


def main():
    conn = connect()
    init_db(conn)
    Handler.conn = conn
    server = ThreadingHTTPServer((HOST, PORT), Handler)
    print(f"notes listening on {HOST}:{PORT}", flush=True)
    try:
        server.serve_forever()
    finally:
        server.server_close()
        conn.close()


if __name__ == "__main__":
    main()
