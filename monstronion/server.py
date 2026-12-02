"""Hardened static file server. Listens on 127.0.0.1 only."""

import os
import threading
from http import HTTPStatus
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import unquote, urlsplit

STRICT_CSP = (
    "default-src 'self'; script-src 'self' 'unsafe-inline'; "
    "style-src 'self' 'unsafe-inline'; img-src 'self' data:; font-src 'self' data:; "
    "form-action 'self'; frame-ancestors 'none'; base-uri 'self'"
)
MAX_CONNECTIONS = 128


class SafeHandler(SimpleHTTPRequestHandler):
    timeout = 60  # drop idle / slow-loris connections
    allow_external = False

    def version_string(self):
        return "server"  # do not leak the Python version

    def log_message(self, *args):
        pass  # no visitor logs

    def _allowed(self, path):
        """The real file must live inside the root and must not be hidden."""
        root = os.path.realpath(self.directory)
        real = os.path.realpath(path)
        if real == root:
            return True
        if not real.startswith(root.rstrip(os.sep) + os.sep):
            return False
        parts = os.path.relpath(real, root).split(os.sep)
        return not any(p.startswith(".") and p != ".well-known" for p in parts)

    def send_head(self):
        try:
            requested = unquote(urlsplit(self.path).path)
            hidden = any(
                part.startswith(".") and part != ".well-known"
                for part in requested.split("/")
            )
            path = self.translate_path(self.path)
            candidates = [path]
            if os.path.isdir(path):
                candidates += [os.path.join(path, i) for i in ("index.html", "index.htm")]
            if hidden or not all(self._allowed(c) for c in candidates if os.path.exists(c)):
                self.send_error(HTTPStatus.NOT_FOUND)
                return None
            return super().send_head()
        except ValueError:  # e.g. NUL byte in the URL
            self.send_error(HTTPStatus.BAD_REQUEST)
            return None

    def list_directory(self, path):
        self.send_error(HTTPStatus.NOT_FOUND)
        return None

    def send_error(self, code, message=None, explain=None):
        code = int(code)
        body = None
        directory = getattr(self, "directory", None)
        if code == 404 and directory:
            custom = os.path.join(directory, "404.html")
            if os.path.isfile(custom) and self._allowed(custom):
                with open(custom, "rb") as fh:
                    body = fh.read()
        if body is None:
            body = f"<!doctype html><title>{code}</title><h1>{code}</h1>".encode()
        self.send_response(code)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Connection", "close")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def send_header(self, keyword, value):
        if keyword.lower() != "last-modified":
            super().send_header(keyword, value)

    def end_headers(self):
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "no-referrer")
        if not self.allow_external:
            self.send_header("Content-Security-Policy", STRICT_CSP)
        super().end_headers()


class LimitedServer(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, *args, **kwargs):
        self._slots = threading.BoundedSemaphore(MAX_CONNECTIONS)
        super().__init__(*args, **kwargs)

    def process_request(self, request, client_address):
        if not self._slots.acquire(blocking=False):
            self.shutdown_request(request)
            return
        try:
            super().process_request(request, client_address)
        except Exception:
            self._slots.release()
            raise

    def process_request_thread(self, request, client_address):
        try:
            super().process_request_thread(request, client_address)
        finally:
            self._slots.release()

    def handle_error(self, request, client_address):
        pass  # visitors disconnecting is normal on Tor


def create_server(root, port, allow_external=False):
    handler = type("Handler", (SafeHandler,), {"allow_external": allow_external})

    def factory(*args, **kwargs):
        return handler(*args, directory=str(root), **kwargs)

    return LimitedServer(("127.0.0.1", port), factory)
