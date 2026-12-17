#!/usr/bin/env python3
"""Serve the triage dashboard: python3 serve_viewer.py [--port 8765]  ->  http://localhost:8765/

Routes: /  (viewer.html), /index (JSON array), /index.jsonl, /details/<file>.json, /run (last run).
Read-only, bound to 127.0.0.1.
"""
import argparse
import http.server
import json
import socketserver
from pathlib import Path

import issue_lib

HERE = Path(__file__).resolve().parent


class H(http.server.BaseHTTPRequestHandler):
    def _send(self, body: bytes, ctype="application/json", code=200):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        d, path = issue_lib.DATA_DIR, self.path.split("?")[0]
        try:
            if path in ("/", "/viewer.html"):
                return self._send((HERE / "viewer.html").read_bytes(), "text/html; charset=utf-8")
            if path == "/index.jsonl":
                f = d / "index.jsonl"
                return self._send(f.read_bytes() if f.exists() else b"", "application/x-ndjson")
            if path == "/index":
                f = d / "index.jsonl"
                rows = [json.loads(l) for l in f.read_text().splitlines() if l.strip()] if f.exists() else []
                for r in rows:
                    r["file_name"] = issue_lib.slug(r["id"]) + ".json"
                return self._send(json.dumps(rows).encode())
            if path == "/run":
                f = d / "last_run.json"
                return self._send(f.read_bytes() if f.exists() else b"{}")
            if path.startswith("/details/") and path.endswith(".json"):
                name = Path(path).name  # no traversal
                f = d / "details" / name
                if f.exists():
                    return self._send(f.read_bytes())
            self._send(b'{"error":"not found"}', code=404)
        except Exception as e:  # noqa: BLE001
            self._send(json.dumps({"error": str(e)}).encode(), code=500)

    def log_message(self, *a):
        pass


class S(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    issue_lib.add_common_args(ap)
    ap.add_argument("--port", type=int, default=8765)
    a = ap.parse_args()
    issue_lib.init_from_args(a)
    with S(("127.0.0.1", a.port), H) as srv:
        print(f"Serving {issue_lib.DATA_DIR} at http://localhost:{a.port}/", flush=True)
        try:
            srv.serve_forever()
        except KeyboardInterrupt:
            pass
