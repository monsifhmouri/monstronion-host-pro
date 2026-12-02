"""Local web control panel. Bound to 127.0.0.1 and protected by a random token."""

import hmac
import json
import secrets
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from . import config, runner, service
from .config import AppError

PAGE = Path(__file__).with_name("panel.html")


def sites_overview():
    rows = []
    for name, site in sorted(config.load_sites().items()):
        row = runner.status(name)
        row["source"] = site.get("root") or f"local app on port {site['port']}"
        row["service"] = service.is_installed(name)
        rows.append(row)
    return rows


def _start(name, duration):
    if service.is_installed(name):
        raise AppError("This site runs as a 24/7 service. Disable it first.")
    seconds = config.parse_duration(duration)
    runner.start_background(name, seconds, wait=2)


def _stop(name):
    if service.is_installed(name):
        raise AppError(f"This site runs as a 24/7 service. Use: monstronion service disable {name}")
    runner.stop(name)


class PanelHandler(BaseHTTPRequestHandler):
    token = ""
    timeout = 60

    def version_string(self):
        return "panel"

    def log_message(self, *args):
        pass

    def _send(self, code, body, content_type="application/json"):
        data = body if isinstance(body, bytes) else json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", f"{content_type}; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; "
            "connect-src 'self'; frame-ancestors 'none'",
        )
        self.end_headers()
        self.wfile.write(data)

    def _local_host(self):
        # blocks DNS-rebinding: the browser must address us as localhost
        host = self.headers.get("Host", "")
        return host.rsplit(":", 1)[0] in ("127.0.0.1", "localhost")

    def _authorized(self):
        given = self.headers.get("X-Token", "")
        return hmac.compare_digest(given.encode(), self.token.encode())

    def do_GET(self):
        url = urlsplit(self.path)
        if not self._local_host():
            return self._send(403, {"error": "forbidden"})
        if url.path == "/":
            return self._send(200, PAGE.read_bytes(), "text/html")
        if not self._authorized():
            return self._send(401, {"error": "bad token"})
        try:
            if url.path == "/api/sites":
                return self._send(200, sites_overview())
            if url.path == "/api/log":
                name = parse_qs(url.query).get("name", [""])[0]
                config.get_site(name)
                return self._send(200, {"lines": runner.tail_log(name, 40)})
        except AppError as exc:
            return self._send(400, {"error": str(exc)})
        return self._send(404, {"error": "not found"})

    def do_POST(self):
        if not self._local_host():
            return self._send(403, {"error": "forbidden"})
        if not self._authorized():
            return self._send(401, {"error": "bad token"})
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 < length <= 4096:
                raise ValueError
            body = json.loads(self.rfile.read(length))
            name = str(body["name"])
        except (ValueError, KeyError, TypeError):
            return self._send(400, {"error": "bad request"})
        try:
            config.get_site(name)
            if self.path == "/api/start":
                _start(name, str(body.get("duration", "forever")))
            elif self.path == "/api/stop":
                _stop(name)
            else:
                return self._send(404, {"error": "not found"})
        except AppError as exc:
            return self._send(400, {"error": str(exc)})
        return self._send(200, {"ok": True})


def create_panel(port):
    token = secrets.token_urlsafe(24)
    handler = type("Panel", (PanelHandler,), {"token": token})
    server = ThreadingHTTPServer(("127.0.0.1", port), handler)
    server.daemon_threads = True
    return server, token


def serve(port, announce):
    try:
        server, token = create_panel(port)
    except OSError as exc:
        raise AppError(f"Cannot open port {port}: {exc.strerror}") from None
    announce(f"http://127.0.0.1:{server.server_address[1]}/#{token}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
