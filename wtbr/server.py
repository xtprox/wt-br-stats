"""Local HTTP server for the dashboard and its JSON API."""
import ipaddress
import json
import logging
import re
import socket
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib import resources
from urllib.parse import urlparse, urlsplit

from . import i18n, replay

log = logging.getLogger(__name__)
# set by the dashboard's language selector; cookies are shared by all ports of localhost, hence the prefix
LANG_COOKIE = re.compile(r"(?:^|;)\s*wtbr_lang=([A-Za-z-]+)")


def pick_language(cookies, default):
    """The language from the cookie if it is still available, otherwise the one from the config."""
    m = LANG_COOKIE.search(cookies or "")
    return m[1] if m and m[1] in i18n.available() else default


def locale_data(language):
    lang, strings = i18n.load(language)
    return {"lang": lang, "strings": strings}


def render_page(template, language, version):
    # "<" is escaped so that a translation cannot close the script tag
    data = json.dumps({**locale_data(language), "available": i18n.available(), "version": version,
                       "tested_game": replay.TESTED_GAME}).replace("<", "\\u003c")
    return template.replace(b"/*LOCALE*/null", data.encode("ascii"))


def is_loopback(host):
    try:
        return host == "localhost" or ipaddress.ip_address(host).is_loopback
    except ValueError:      # some other name
        return False


def host_allowed(header, bound_host):
    """False for a foreign Host header on a local-only server.

    Another site can point its own domain at 127.0.0.1 (DNS rebinding), but the browser still sends that domain here.
    """
    if not is_loopback(bound_host):
        return True
    try:
        return is_loopback(urlsplit("//" + (header or "")).hostname or "")
    except ValueError:
        return False


def make_handler(db, scanner, language, host, version, releases):
    page = resources.files("wtbr").joinpath("static/index.html").read_bytes()

    def meta():
        m = db.meta()
        # compared here and not when it was downloaded, so the message goes away after an update of the app
        return {**m, "new_release": releases.newer(m.get("latest_release")) if releases else ""}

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

        def _host_ok(self):
            if host_allowed(self.headers.get("Host"), host):
                return True
            self._send(403, {"error": "forbidden"})
            return False

        def do_GET(self):
            if not self._host_ok():
                return
            path = urlparse(self.path).path
            if path in ("/", "/index.html"):
                lang = pick_language(self.headers.get("Cookie"), language)
                return self._send(200, render_page(page, lang, version), "text/html; charset=utf-8")
            if path == "/favicon.ico":
                return self._send(204, b"", "image/x-icon")
            if path == "/api/data":
                # version goes first: a battle saved in between then triggers one more refresh
                return self._send(200, {"version": db.version(), "battles": db.battles(), "setups": db.setups(),
                                        "enemy_units": db.enemy_units(), "names": db.unit_names(),
                                        "maps": db.map_names(), "meta": meta()})
            if path == "/api/status":
                return self._send(200, {"version": db.version(), "meta": meta()})
            if path.startswith("/api/locales/"):
                code = path.rsplit("/", 1)[-1]
                if code in i18n.available():
                    return self._send(200, locale_data(code))
            return self._send(404, {"error": "not found"})

        def do_POST(self):
            if not self._host_ok():
                return
            path = urlparse(self.path).path
            # browsers send Origin with every POST; tools such as curl do not, and they are allowed
            if self.headers.get("Origin") not in (None, "http://%s" % self.headers.get("Host")):
                return self._send(403, {"error": "forbidden"})
            if path == "/api/scan":
                added = scanner.scan_once()
                return self._send(200, {"added": added})
            if path.startswith("/api/setups/"):
                key = path.rsplit("/", 1)[-1]
                try:
                    length = int(self.headers.get("Content-Length") or 0)
                except ValueError:
                    length = -1
                if length < 0:      # read(-1) would wait until the other side closes the connection
                    return self._send(400, {"error": "bad content length"})
                try:
                    data = json.loads(self.rfile.read(min(length, 4096)) or b"{}")
                except ValueError:
                    data = None
                if not isinstance(data, dict):
                    return self._send(400, {"error": "bad json"})
                db.set_alias(key, str(data.get("alias") or "")[:80])
                return self._send(200, {"ok": True})
            return self._send(404, {"error": "not found"})

    return Handler


class Server(ThreadingHTTPServer):
    """Refuses a port that is already in use.

    On Windows the default SO_REUSEADDR lets two copies share one port, and the old copy keeps answering.
    """
    if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
        allow_reuse_address = False

        def server_bind(self):
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            super().server_bind()


def create(db, scanner, host, port, language=i18n.DEFAULT, version="dev", releases=None):
    """Bind the port; raises OSError if it is taken."""
    return Server((host, port), make_handler(db, scanner, language, host, version, releases))


def url(httpd):
    host, port = httpd.server_address[:2]
    return "http://%s:%d/" % ("localhost" if host in ("127.0.0.1", "0.0.0.0") else host, port)


def serve(httpd):
    log.info("dashboard: %s", url(httpd))
    httpd.serve_forever()
