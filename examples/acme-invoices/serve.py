"""Acme Invoices demo server: static files plus a tiny in-memory JSON API.

Each process is its own throwaway "demo instance": data lives in memory and is seeded at
start, so a film never touches anything real.

    ACME_DEMO_PASSWORD=... python serve.py --port 5199
"""

from __future__ import annotations

import argparse
import json
import os
import secrets
from http import HTTPStatus
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent
PASSWORD = os.environ.get("ACME_DEMO_PASSWORD", "demo-password-123")
SESSIONS: set[str] = set()

DATA = {
    "customers": [
        {"name": "Northwind Traders", "email": "billing@northwind.example"},
        {"name": "Globex", "email": "ap@globex.example"},
        {"name": "Initech", "email": "finance@initech.example"},
    ],
    "invoices": [
        {"id": 3, "number": "INV-0003", "customer": "Globex", "total": 1840.0, "status": "sent", "due": "2026-12-20"},
        {"id": 2, "number": "INV-0002", "customer": "Initech", "total": 420.5, "status": "draft", "due": "2026-12-28"},
        {"id": 1, "number": "INV-0001", "customer": "Northwind Traders", "total": 960.0, "status": "sent", "due": "2026-12-05"},
    ],
}


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *a, **kw):
        super().__init__(*a, directory=str(ROOT), **kw)

    def log_message(self, fmt, *args):  # quiet
        pass

    def _json(self, obj, status=HTTPStatus.OK, cookie: str | None = None):
        body = json.dumps(obj).encode()
        self.send_response(status)
        self.send_header("content-type", "application/json")
        self.send_header("content-length", str(len(body)))
        if cookie:
            self.send_header("set-cookie", f"acme_session={cookie}; Path=/; HttpOnly; SameSite=Lax")
        self.end_headers()
        self.wfile.write(body)

    def _signed_in(self) -> bool:
        for part in (self.headers.get("cookie") or "").split(";"):
            k, _, v = part.strip().partition("=")
            if k == "acme_session" and v in SESSIONS:
                return True
        return False

    def do_GET(self):
        if self.path == "/api/me":
            if not self._signed_in():
                return self._json({"signedIn": False})
            return self._json({"signedIn": True, "name": "Demo User", "email": "demo@acme.test"})
        if self.path == "/api/data":
            if not self._signed_in():
                return self._json({"error": "sign in"}, HTTPStatus.UNAUTHORIZED)
            return self._json(DATA)
        if self.path.startswith("/api/"):
            return self._json({"error": "not found"}, HTTPStatus.NOT_FOUND)
        return super().do_GET()

    def do_POST(self):
        length = int(self.headers.get("content-length") or 0)
        try:
            body = json.loads(self.rfile.read(length) or b"{}")
        except ValueError:
            return self._json({"error": "bad json"}, HTTPStatus.BAD_REQUEST)
        if self.path == "/api/login":
            if body.get("password") == PASSWORD:
                sid = secrets.token_hex(16)
                SESSIONS.add(sid)
                return self._json({"ok": True}, cookie=sid)
            return self._json({"error": "wrong password"}, HTTPStatus.UNAUTHORIZED)
        if self.path == "/api/invoices":
            if not self._signed_in():
                return self._json({"error": "sign in"}, HTTPStatus.UNAUTHORIZED)
            lines = body.get("lines") or []
            total = round(sum(float(x.get("qty") or 0) * float(x.get("price") or 0) for x in lines), 2)
            nid = max((i["id"] for i in DATA["invoices"]), default=0) + 1
            inv = {
                "id": nid,
                "number": f"INV-{nid:04d}",
                "customer": str(body.get("customer", ""))[:80],
                "total": total,
                "status": "sent" if body.get("status") == "sent" else "draft",
                "due": str(body.get("due", ""))[:10],
                "payLink": f"pay.acme.test/{secrets.token_hex(3)}",
            }
            DATA["invoices"].insert(0, inv)
            return self._json(inv, HTTPStatus.CREATED)
        return self._json({"error": "not found"}, HTTPStatus.NOT_FOUND)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=5199)
    ap.add_argument("--host", default="127.0.0.1")
    args = ap.parse_args()
    srv = ThreadingHTTPServer((args.host, args.port), Handler)
    print(f"Acme Invoices demo instance on http://{args.host}:{args.port}", flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
