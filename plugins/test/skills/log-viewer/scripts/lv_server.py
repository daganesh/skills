"""Static viewer + session data over http.server (127.0.0.1 only, read-only)."""
from __future__ import annotations

import json
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlparse

UI = Path(__file__).resolve().parent.parent / "ui"
MIME = {".html": "text/html; charset=utf-8", ".css": "text/css", ".json": "application/json",
        ".txt": "text/plain; charset=utf-8", ".mermaid": "text/plain; charset=utf-8", ".log": "text/plain; charset=utf-8"}


def make_handler(sessions_dir):
    root = Path(sessions_dir).resolve()

    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def _send(self, code, body, mime="text/plain"):
            try:
                self.send_response(code)
                self.send_header("Content-Type", mime)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            except (BrokenPipeError, ConnectionResetError):
                pass

        def _file(self, p):
            if p and p.is_file():
                self._send(200, p.read_bytes(), MIME.get(p.suffix, "text/plain; charset=utf-8"))
            else:
                self._send(404, b"not found")

        def do_GET(self):
            path = unquote(urlparse(self.path).path)
            if path in ("/", "/index.html"):
                return self._file(UI / "index.html")
            if path == "/style.css":
                return self._file(UI / "style.css")
            if path == "/api/sessions":
                out = []
                for d in sorted(root.iterdir(), reverse=True) if root.exists() else []:
                    if (d / "session.json").exists():
                        m = json.loads((d / "session.json").read_text())
                        out.append({"id": d.name, "entries": m.get("entries"), "errors": m.get("errors")})
                return self._send(200, json.dumps(out).encode(), "application/json")
            if path.startswith("/api/sessions/"):
                rel = path[len("/api/sessions/"):]
                try:
                    p = (root / rel).resolve()
                    p.relative_to(root)
                except (ValueError, OSError):
                    return self._send(403, b"forbidden")
                if p.suffix not in MIME or "raw" in p.relative_to(root).parts[1:2]:
                    return self._send(404, b"not found")
                return self._file(p)
            self._send(404, b"not found")

    return H


def serve(sessions_dir, port, open_browser=True):
    srv = ThreadingHTTPServer(("127.0.0.1", port), make_handler(sessions_dir))
    url = f"http://127.0.0.1:{port}/"
    print(f"Serving {sessions_dir} at {url}  (Ctrl-C to stop)", flush=True)
    if open_browser:
        threading.Timer(0.5, lambda: webbrowser.open(url)).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        srv.server_close()
