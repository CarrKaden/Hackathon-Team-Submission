"""Phone-style demo web app. No extra dependencies (standard library server).

    uv run python -m foodtruck.app        # then open http://localhost:8000
"""

from __future__ import annotations

import json
import os
import socket
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from foodtruck import dashboard
from foodtruck.agent import chat, load_profile
from foodtruck.features import memory

STATIC = Path(__file__).with_name("static")
PORT = int(os.getenv("PORT", "8000"))
# HOST=0.0.0.0 lets phones on the same Wi-Fi open it. Anyone on that network can then
# use it (and your API credits), so only turn it on for the demo.
HOST = os.getenv("HOST", "127.0.0.1")


class Handler(BaseHTTPRequestHandler):
    def _send(self, code: int, body: bytes, content_type: str) -> None:
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _json(self, code: int, data: dict) -> None:
        self._send(code, json.dumps(data, ensure_ascii=False).encode("utf-8"), "application/json")

    def do_GET(self) -> None:
        if self.path in ("/", "/index.html"):
            self._send(200, (STATIC / "index.html").read_bytes(), "text/html; charset=utf-8")
        elif self.path == "/dashboard":
            self._send(200, (STATIC / "dashboard.html").read_bytes(), "text/html; charset=utf-8")
        elif self.path == "/api/profile":
            self._json(200, load_profile())
        elif self.path.startswith("/api/dashboard"):
            try:
                self._json(200, dashboard.build(force="refresh=1" in self.path))
            except Exception as exc:
                traceback.print_exc()
                self._json(500, {"error": f"{type(exc).__name__}: {exc}"})
        else:
            self._send(404, b"Not found", "text/plain")

    def do_POST(self) -> None:
        if self.path == "/api/log":
            try:
                length = int(self.headers.get("Content-Length", 0))
                p = json.loads(self.rfile.read(length) or b"{}")
                if not (p.get("note") or "").strip():
                    self._json(400, {"error": "note is required"})
                    return
                self._json(200, {"saved": memory.add(p["note"], p.get("rating", "info"), p.get("spot", ""))})
            except Exception as exc:
                self._json(500, {"error": f"{type(exc).__name__}: {exc}"})
            return
        if self.path != "/api/chat":
            self._send(404, b"Not found", "text/plain")
            return
        try:
            length = int(self.headers.get("Content-Length", 0))
            payload = json.loads(self.rfile.read(length) or b"{}")
            history = payload.get("history") or []
            if not history or history[-1].get("role") != "user":
                self._json(400, {"error": "history must end with a user message"})
                return
            self._json(200, chat(history))
        except Exception as exc:
            traceback.print_exc()
            self._json(500, {"error": f"{type(exc).__name__}: {exc}"})


def lan_ip() -> str:
    """This laptop's address on the local Wi-Fi (no traffic is sent)."""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("10.255.255.255", 1))
        return s.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        s.close()


if __name__ == "__main__":
    missing = [k for k in ("ANTHROPIC_API_KEY", "TAVILY_API_KEY") if not os.getenv(k)]
    if missing:
        print(f"Warning: missing {', '.join(missing)} in .env; chat requests will fail.")
    print(f"Food truck assistant running at http://localhost:{PORT}")
    if HOST == "0.0.0.0":
        print(f"On your phone (same Wi-Fi): http://{lan_ip()}:{PORT}")
    ThreadingHTTPServer((HOST, PORT), Handler).serve_forever()
