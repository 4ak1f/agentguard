"""Local web interface. Standard library only, bound to this machine. Besides what is posted, it reads
coding-agent session folders, and only when asked to scan them."""

from __future__ import annotations

import json
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib import resources
from typing import Any

from . import service

MAX_BODY = 64 * 1024 * 1024
TYPES = {
    ".html": "text/html; charset=utf-8",
    ".js": "text/javascript",
    ".css": "text/css",
    ".woff2": "font/woff2",
    ".svg": "image/svg+xml",
    ".txt": "text/plain; charset=utf-8",
}
CSP = (
    "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
    "frame-ancestors 'none'; base-uri 'none'; form-action 'none'"
)


class Handler(BaseHTTPRequestHandler):
    server_version = "AgentGuard"
    timeout = 60

    def log_message(self, format: str, *args: Any) -> None:
        pass

    def _send(self, status: int, body: bytes, content_type: str) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Content-Security-Policy", CSP)
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _json(self, status: int, data: Any) -> None:
        self._send(status, json.dumps(data).encode(), "application/json")

    def _local(self) -> bool:
        """A page on another site must not reach us, even by pointing its own name at 127.0.0.1."""
        host = self.headers.get("Host", "").rsplit(":", 1)[0]
        if host in ("127.0.0.1", "localhost", "[::1]"):
            return True
        self._json(HTTPStatus.FORBIDDEN, {"error": "this server only answers to localhost"})
        return False

    def do_GET(self) -> None:
        if not self._local():
            return
        path = self.path.split("?", 1)[0]
        if path == "/api/examples":
            self._json(200, service.examples())
        elif path == "/api/measured":
            self._json(200, service.measured())
        elif path == "/api/local":
            self._json(200, service.local())
        elif path == "/api/hook":
            self._json(200, service.hook_settings())
        elif path == "/api/incidents":
            self._json(200, service.incidents())
        elif path.startswith("/api/examples/"):
            try:
                self._json(200, service.example(path.removeprefix("/api/examples/")))
            except KeyError:
                self._json(404, {"error": "no such example"})
        else:
            self._static("index.html" if path == "/" else path.lstrip("/"))

    def _static(self, name: str) -> None:
        parts = name.split("/")
        if any(p in ("", ".", "..") or "\\" in p or ":" in p for p in parts):
            self._json(404, {"error": "not found"})
            return
        file = resources.files("agentguard").joinpath("web", *parts)
        if not file.is_file():
            self._json(404, {"error": "not found (is the interface built? see web/README)"})
            return
        suffix = name[name.rfind(".") :]
        self._send(200, file.read_bytes(), TYPES.get(suffix, "application/octet-stream"))

    def do_POST(self) -> None:
        if not self._local():
            return
        if self.headers.get_content_type() != "application/json":
            self._json(HTTPStatus.UNSUPPORTED_MEDIA_TYPE, {"error": "send application/json"})
            return
        try:
            length = int(self.headers.get("Content-Length", ""))
        except ValueError:
            length = -1
        if not 0 <= length <= MAX_BODY:
            self._json(HTTPStatus.REQUEST_ENTITY_TOO_LARGE, {"error": "the upload limit is 64 MB"})
            return
        try:
            body = json.loads(self.rfile.read(length))
            if not isinstance(body, dict):
                raise ValueError("the request must be a JSON object")
            if self.path == "/api/analyze":
                result = service.analyze(body.get("files"), body.get("policy", {}))
            elif self.path == "/api/gate":
                result = service.gate(body.get("baseline"), body.get("candidate"), body.get("options", {}))
            elif self.path == "/api/inspect":
                result = service.inspect(body)
            elif self.path == "/api/scan-local":
                result = service.scan_local()
            elif self.path == "/api/scan":
                result = service.scan(body.get("files"))
            else:
                self._json(404, {"error": "not found"})
                return
        except (OSError, ValueError, TypeError, KeyError, AttributeError, RecursionError) as error:
            self._json(400, {"error": str(error)[:500]})
            return
        self._json(200, result)


def make_server(port: int = 8321) -> ThreadingHTTPServer:
    return ThreadingHTTPServer(("127.0.0.1", port), Handler)
