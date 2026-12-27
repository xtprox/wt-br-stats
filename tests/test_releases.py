import io
import json
import unittest
from unittest import mock

from wtbr import db as dbmod, releases
from wtbr.scanner import Scanner

from .test_db import DbTestCase


class VersionTest(unittest.TestCase):
    def test_number(self):
        for text, expected in (("v1.0.2", (1, 0, 2)), ("1.0.2-3-g0fad7f0-dirty", (1, 0, 2)), ("1.10.0", (1, 10, 0)),
                               ("dev", None), ("", None), ("v1.0", None), ("1.0.2.3", None), ("x1.0.2", None)):
            with self.subTest(text):
                self.assertEqual(releases.number(text), expected)

    def test_newer(self):
        for own, tag, expected in (("1.0.2", "v1.0.3", "1.0.3"), ("1.9.0", "v1.10.0", "1.10.0"), ("1.0.2", "v1.0.2", ""),
                                   ("1.0.3", "v1.0.2", ""), ("1.0.2-3-g0fad7f0", "v1.0.2", ""), ("dev", "v1.0.2", ""),
                                   ("1.0.2", "", ""), ("1.0.2", None, "")):
            with self.subTest(own=own, tag=tag):
                self.assertEqual(releases.ReleaseCheck(None, own).newer(tag), expected)


class FetchTest(unittest.TestCase):
    def fetch(self, answer):
        with mock.patch("urllib.request.urlopen", return_value=io.BytesIO(json.dumps(answer).encode())) as urlopen:
            return releases.fetch(), urlopen.call_args[0][0]

    def test_request_holds_nothing_about_the_user(self):
        tag, request = self.fetch({"tag_name": "v1.0.3"})
        self.assertEqual((tag, request.full_url, request.data), ("v1.0.3", releases.URL, None))
        self.assertEqual(dict(request.header_items()), {"User-agent": "wt-br-stats", "Accept": "application/vnd.github+json"})

    def test_unexpected_answer(self):
        for answer in ({}, {"tag_name": "<b>new</b>"}):
            with self.subTest(answer), self.assertRaises((KeyError, ValueError)):
                self.fetch(answer)


class ReleaseCheckTest(DbTestCase):
    def setUp(self):
        super().setUp()
        self.db = dbmod.Database(self.path)
        self.now = 1_800_000_000

    def requests(self, hours=0, version="1.0.2", **fetch):
        """Number of requests made by a newly started app, so many hours later."""
        self.now += hours * 3600
        with mock.patch("wtbr.releases.fetch", **fetch or {"return_value": "v1.0.3"}) as f, \
                mock.patch("time.time", return_value=self.now):
            releases.ReleaseCheck(self.db, version).update()
        return f.call_count

    def test_once_a_day_also_after_a_restart(self):
        self.assertEqual([self.requests(h) for h in (0, 1, 22, 1, 23)], [1, 0, 0, 1, 0])
        self.assertEqual(self.db.meta()["latest_release"], "v1.0.3")
        self.assertEqual(self.requests(-100), 1)        # the clock was set back

    def test_failure_keeps_the_known_release_and_waits_a_day(self):
        self.requests()
        self.assertEqual(self.requests(24, side_effect=OSError("no network")), 1)
        self.assertEqual(self.db.meta()["latest_release"], "v1.0.3")
        self.assertEqual((self.requests(23), self.requests(1)), (0, 1))

    def test_no_request_without_a_version(self):
        self.assertEqual(self.requests(version="dev"), 0)

    def test_scanner_checks_also_after_a_failed_scan(self):
        class Stop(Exception):
            pass
        for error in (None, ValueError("broken")):
            check = mock.Mock()
            check.update.side_effect = error        # must not stop the scanner either
            scanner = Scanner(self.db, self.dir, releases=check)
            with self.subTest(error), mock.patch.object(scanner, "scan_once", side_effect=OSError), \
                    mock.patch("time.sleep", side_effect=Stop), self.assertRaises(Stop):
                scanner.run_forever()
            check.update.assert_called_once_with()
