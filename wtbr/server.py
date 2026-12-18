"""Local HTTP server for the dashboard and its JSON API."""
import json
import logging
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib import resources
from urllib.parse import urlparse

log = logging.getLogger(__name__)


def make_handler(db, scanner):
    page = resources.files("wtbr").joinpath("static/index.html").read_bytes()

    class Handler(BaseHTTPRequestHandler):
        server_version = "wt-br-stats"

        def log_message(self, fmt, *args):
            log.debug("%s - %s", self.address_string(), fmt % args)

        def _send(self, code, body, ctype="application/json; charset=utf-8"):
            if not isinstance(body, bytes):
                body = json.dumps(body, ensure_ascii=False).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            path = urlparse(self.path).path
            if path in ("/", "/index.html"):
                return self._send(200, page, "text/html; charset=utf-8")
            if path == "/favicon.ico":
                return self._send(204, b"", "image/x-icon")
            if path == "/api/data":
                return self._send(200, {"battles": db.battles(), "setups": db.setups(),
                                        "names": db.unit_names(), "meta": db.meta()})
            return self._send(404, {"error": "not found"})

        def do_POST(self):
            path = urlparse(self.path).path
            # only accept same-origin requests from the dashboard itself
            if self.headers.get("Origin") not in (None, "http://%s" % self.headers.get("Host")):
                return self._send(403, {"error": "forbidden"})
            if path == "/api/scan":
                added = scanner.scan_once()
                return self._send(200, {"added": added})
            if path.startswith("/api/setups/"):
                key = path.rsplit("/", 1)[-1]
                length = int(self.headers.get("Content-Length") or 0)
                try:
                    alias = json.loads(self.rfile.read(min(length, 4096)) or b"{}").get("alias", "")
                except ValueError:
                    return self._send(400, {"error": "bad json"})
                db.set_alias(key, str(alias)[:80])
                return self._send(200, {"ok": True})
            return self._send(404, {"error": "not found"})

    return Handler


def serve(db, scanner, host, port):
    httpd = ThreadingHTTPServer((host, port), make_handler(db, scanner))
    log.info("dashboard: http://%s:%d/", "localhost" if host in ("127.0.0.1", "0.0.0.0") else host, port)
    httpd.serve_forever()
