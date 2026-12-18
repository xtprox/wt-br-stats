import os
import shutil
from unittest import mock

from wtbr import db as dbmod
from wtbr.scanner import Scanner

from . import fake_replay as fake
from .test_db import DbTestCase

BROKEN = b"\xff" * 100


class ScannerTest(DbTestCase):
    def setUp(self):
        super().setUp()
        self.replays = os.path.join(self.dir, "replays")
        os.mkdir(self.replays)
        self.db = dbmod.Database(self.path)
        self.scanner = Scanner(self.db, self.replays)

    def write(self, name="a.wrpl", **kw):
        return fake.write(self.replays, name=name, **kw)

    def status(self, name="a.wrpl"):
        state = self.db.file_state(name)
        return state and state["status"]

    def test_new_battles_are_read_once(self):
        self.write("a.wrpl")
        self.write("B.WRPL")
        self.write("notes.txt")
        self.assertEqual(self.scanner.scan_once(), 2)
        self.assertEqual(self.scanner.scan_once(), 0)
        self.assertEqual(len(self.db.battles()), 2)
        self.assertIn("last_scan", self.db.meta())

    def test_file_still_being_written(self):
        self.write(age=5)
        self.assertEqual(self.scanner.scan_once(), 0)
        self.assertIsNone(self.status())

    def test_running_battle_is_read_when_it_ends(self):
        self.write(block=b"")
        self.assertEqual(self.scanner.scan_once(), 0)
        self.assertEqual(self.status(), "pending")
        self.write()
        self.assertEqual(self.scanner.scan_once(), 1)
        self.assertEqual(self.status(), "ok")

    def test_gives_up_without_results_after_6_hours(self):
        self.write(block=b"", age=7 * 3600)
        self.scanner.scan_once()
        self.assertEqual(self.status(), "skipped")

    def test_locked_file_is_read_later(self):
        self.write()
        with mock.patch("wtbr.replay.open", side_effect=PermissionError, create=True):
            self.scanner.scan_once()
        self.assertEqual(self.status(), "pending")
        self.assertEqual(self.scanner.scan_once(), 1)

    def test_rescan_retries_failed_replays(self):
        self.write("ok.wrpl")
        self.write("skipped.wrpl")
        self.write("error.wrpl")
        self.scanner.scan_once()
        for name in ("skipped", "error"):       # as if an older parser could not read them
            self.sql("DELETE FROM battles WHERE file = '%s.wrpl'" % name)
            self.sql("UPDATE files SET status = '%s' WHERE name = '%s.wrpl'" % (name, name))
        self.assertEqual(self.scanner.scan_once(), 0)
        self.assertEqual(self.scanner.scan_once(retry_failed=True), 2)
        self.assertEqual(len(self.db.battles()), 3)

    def test_reports_failed_replays_that_still_exist(self):
        path = self.write("bad.wrpl", block=BROKEN)
        self.write("empty.wrpl", players=[])
        self.scanner.scan_once()
        self.assertEqual((self.status("bad.wrpl"), self.status("empty.wrpl")), ("error", "skipped"))
        self.assertEqual(self.db.meta()["error_files"], "1")
        os.remove(path)
        self.scanner.scan_once()
        self.assertEqual(self.db.meta()["error_files"], "0")

    def test_reports_a_missing_folder(self):
        shutil.rmtree(self.replays)
        self.assertEqual(self.scanner.scan_once(), 0)
        self.assertEqual(self.db.meta()["folder_problem"], self.replays)
        os.mkdir(self.replays)
        self.scanner.scan_once()
        self.assertEqual(self.db.meta()["folder_problem"], "")

    def test_fills_the_session_type_of_old_battles(self):
        self.write("here.wrpl", session_type=7)
        gone = self.write("gone.wrpl")
        self.scanner.scan_once()
        self.sql("UPDATE battles SET session_type = NULL")
        os.remove(gone)
        self.scanner.scan_once()
        self.assertEqual(sorted(self.sql("SELECT file, session_type FROM battles")), [("gone.wrpl", None), ("here.wrpl", 7)])

    def test_backup(self):
        self.write()
        self.scanner.scan_once()
        self.assertEqual(self.files("daily"), [])                 # off unless asked for
        Scanner(self.db, self.replays, backup_dir=self.dir, backup_keep=1).scan_once()
        self.assertEqual(len(self.files("daily")), 1)

    def test_failed_backup_does_not_stop_the_scan(self):
        self.write()
        self.assertEqual(Scanner(self.db, self.replays, backup_dir=self.path, backup_keep=1).scan_once(), 1)
