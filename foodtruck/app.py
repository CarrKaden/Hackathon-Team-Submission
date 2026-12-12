"""Phone-style demo web app. No extra dependencies (standard library server).

    uv run python -m foodtruck.app        # then open http://localhost:8000
"""

from __future__ import annotations

import json
import os
import socket
import threading
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from foodtruck.agent import chat, load_profile

STATIC = Path(__file__).with_name("static")
SAVED = Path(__file__).with_name("saved_answers.json")  # written by foodtruck.save_demo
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

    def _stream(self, history: list[dict]) -> None:
        """One JSON object per line: progress steps as they happen, then the answer or an error."""
        self.send_response(200)
        self.send_header("Content-Type", "application/x-ndjson")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        lock = threading.Lock()  # searches report progress from several threads

        def emit(event: dict) -> None:
            try:
                with lock:
                    self.wfile.write(json.dumps(event, ensure_ascii=False).encode("utf-8") + b"\n")
                    self.wfile.flush()
            except OSError:
                pass  # the phone disconnected; let the answer finish quietly

        try:
            emit({"type": "answer", **chat(history, emit=emit)})
        except Exception as exc:
            traceback.print_exc()
            emit({"type": "error", "error": type(exc).__name__})

    def do_GET(self) -> None:
        if self.path in ("/", "/index.html"):
            self._send(200, (STATIC / "index.html").read_bytes(), "text/html; charset=utf-8")
        elif self.path == "/api/profile":
            self._json(200, load_profile())
        elif self.path == "/api/saved":
            self._json(200, json.loads(SAVED.read_text(encoding="utf-8")) if SAVED.exists() else {})
        else:
            self._send(404, b"Not found", "text/plain")

    def do_POST(self) -> None:
        if self.path not in ("/api/chat", "/api/chat/stream"):
            self._send(404, b"Not found", "text/plain")
            return
        try:
            length = int(self.headers.get("Content-Length", 0))
            payload = json.loads(self.rfile.read(length) or b"{}")
            history = payload.get("history") or []
            if not history or history[-1].get("role") != "user":
                self._json(400, {"error": "history must end with a user message"})
                return
            if self.path == "/api/chat/stream":
                self._stream(history)
            else:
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
