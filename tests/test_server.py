import http.client
import json
import os
import threading

from wtbr import db as dbmod, releases, server
from wtbr.scanner import Scanner

from . import fake_replay as fake
from .test_db import DbTestCase


class ServerTestCase(DbTestCase):
    def setUp(self):
        super().setUp()
        self.db = dbmod.Database(self.path)
        replays = os.path.join(self.dir, "replays")
        os.mkdir(replays)
        fake.write(replays)
        self.scanner = Scanner(self.db, replays)
        self.httpd = server.create(self.db, self.scanner, "127.0.0.1", 0, version="1.2.3",
                                   releases=releases.ReleaseCheck(self.db, "1.2.3"))
        self.port = self.httpd.server_address[1]
        thread = threading.Thread(target=self.httpd.serve_forever, kwargs={"poll_interval": 0.02})
        thread.start()
        self.addCleanup(thread.join)
        self.addCleanup(self.httpd.server_close)
        self.addCleanup(self.httpd.shutdown)

    def request(self, method, path, body=None, **headers):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        try:
            c.request(method, path, body, headers)
            r = c.getresponse()
            data = r.read()
            return r.status, json.loads(data) if "json" in r.headers["Content-Type"] else data.decode()
        finally:
            c.close()


class ServerTest(ServerTestCase):
    def test_scan_and_data(self):
        self.assertEqual(self.request("POST", "/api/scan"), (200, {"added": 1}))
        code, data = self.request("GET", "/api/data")
        self.assertEqual((code, len(data["battles"]), len(data["setups"])), (200, 1, 1))
        counts = data["enemy_units"]["battles"][str(data["battles"][0]["id"])]
        self.assertEqual({tuple(data["enemy_units"]["units"][int(i)]): n for i, n in counts.items()},
                         {("germany", "tank_a"): 2, ("usa", "tank_a"): 1})
        self.assertEqual(self.request("GET", "/api/status")[1]["version"], data["version"])

    def test_new_release(self):
        for tag, expected in (("", ""), ("v1.2.3", ""), ("v1.3.0", "1.3.0")):
            self.db.set_meta("latest_release", tag)
            for path in ("/api/status", "/api/data"):
                with self.subTest(tag=tag, path=path):
                    self.assertEqual(self.request("GET", path)[1]["meta"]["new_release"], expected)

    def test_page_language(self):
        for cookie, lang in (("", "en"), ("a=b; wtbr_lang=uk", "uk"), ("wtbr_lang=ru", "en"), ("wtbr_lang=xx", "en")):
            with self.subTest(cookie=cookie):
                code, page = self.request("GET", "/", Cookie=cookie)
                self.assertEqual(code, 200)
                self.assertNotIn("/*LOCALE*/null", page)
                self.assertIn('"lang": "%s"' % lang, page)
                self.assertIn('"version": "1.2.3"', page)

    def test_locales(self):
        self.assertEqual(self.request("GET", "/api/locales/uk")[1]["lang"], "uk")
        for path in ("/api/locales/ru", "/api/locales/..%2Fconfig", "/nothing"):
            self.assertEqual(self.request("GET", path)[0], 404)

    def test_setup_name(self):
        self.request("POST", "/api/scan")
        key = self.db.setups()[0]["key"]
        self.assertEqual(self.request("POST", "/api/setups/" + key, json.dumps({"alias": "x" * 100}))[0], 200)
        self.assertEqual(self.db.setups()[0]["alias"], "x" * 80)
        version = self.db.version()
        self.request("POST", "/api/setups/" + key, json.dumps({"alias": "other"}))
        self.assertNotEqual(self.db.version(), version)     # the dashboard reloads in other tabs too
        for body in ("{", "[]", "1"):
            self.assertEqual(self.request("POST", "/api/setups/" + key, body)[0], 400)

    def test_unusable_content_length(self):
        for value in ("abc", "-1", "1.5", "9" * 5000):
            with self.subTest(value[:5]):
                self.assertEqual(self.request("POST", "/api/setups/x", "{}", **{"Content-Length": value}),
                                 (400, {"error": "bad content length"}))

    def test_foreign_sites_are_rejected(self):
        self.assertEqual(self.request("GET", "/api/data", Host="evil.example")[0], 403)
        self.assertEqual(self.request("POST", "/api/scan", Host="evil.example")[0], 403)
        self.assertEqual(self.request("POST", "/api/scan", Origin="http://evil.example")[0], 403)
        self.assertEqual(self.db.battles(), [])
        own = "localhost:%d" % self.port
        self.assertEqual(self.request("POST", "/api/scan", Host=own, Origin="http://" + own)[0], 200)

    def test_port_in_use(self):
        with self.assertRaises(OSError):
            server.create(self.db, None, "127.0.0.1", self.port)
