import io
import json
import logging
import os
import shutil
import unittest
from unittest import mock

from wtbr import db as dbmod, replay, unitnames
from wtbr.scanner import Scanner

from . import fake_replay as fake
from .test_db import DbTestCase

BROKEN = b"\xff" * 100


class ReplaysTestCase(DbTestCase):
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


class ScannerTest(ReplaysTestCase):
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

    def autosaves(self, *days):
        """Only these replays are in the folder now, as if the game had deleted the others."""
        for name in os.listdir(self.replays):
            os.remove(os.path.join(self.replays, name))
        for day in days:
            self.write("#2026.12.%02d 20.00.00.wrpl" % day)
        self.scanner.scan_once()
        return self.db.meta().get("missed_battles")

    @mock.patch("wtbr.scanner.AUTOSAVES_FULL", 3)
    def test_reports_battles_deleted_before_they_were_read(self):
        self.assertIsNone(self.autosaves(1, 2, 3))              # the first scan: no idea what was there before
        self.assertIsNone(self.autosaves(3, 4, 5))              # 3 is known, so only older ones were deleted
        self.assertIsNone(self.autosaves(7, 8))                 # not full: the user deleted them, not the game
        missed = self.autosaves(11, 12, 13)
        self.assertEqual(json.loads(missed), {"from": "2026-12-08 20:00", "to": "2026-12-11 20:00"})
        self.assertEqual(self.autosaves(12, 13, 14), missed)    # stays, the battles are still missing
        self.assertEqual(self.autosaves(1, 9, 10), missed)      # 1 is known
        self.assertEqual(self.autosaves(4, 5, 6), missed)       # 4 is known

    @mock.patch("wtbr.scanner.AUTOSAVES_FULL", 2)
    def test_other_replays_are_not_missed_battles(self):
        self.write("best battle.wrpl")
        self.scanner.scan_once()
        self.assertIsNone(self.autosaves(5, 6))                 # no autosave was read before
        self.assertIsNone(self.autosaves(2, 3))                 # older than the known ones: a folder from elsewhere

    def test_renamed_replay_is_counted_once(self):
        start = 1_700_000_000
        self.write("old.wrpl", start=start)
        self.write("next.wrpl", start=start + 900)
        self.assertEqual(self.scanner.scan_once(), 2)
        os.rename(os.path.join(self.replays, "old.wrpl"), os.path.join(self.replays, "best battle.wrpl"))
        self.assertEqual(self.scanner.scan_once(), 0)
        self.assertEqual([b["file"] for b in self.db.battles()], ["best battle.wrpl", "next.wrpl"])
        self.assertEqual(self.sql("SELECT COUNT(*) FROM players"), [(10,)])

    def test_copy_of_a_replay_is_counted_once(self):
        self.write("a.wrpl", start=1_700_000_000)
        self.write("b.wrpl", start=1_700_000_000)
        self.assertEqual(self.scanner.scan_once(), 1)
        version = self.db.version()
        self.assertEqual(self.scanner.scan_once(), 0)
        self.assertEqual(self.db.version(), version)        # the two files do not replace each other forever
        self.assertEqual(len(self.db.battles()), 1)

    def test_battles_of_another_account_are_not_copies(self):
        self.write("a.wrpl", start=1_700_000_000)
        self.scanner.scan_once()
        self.scanner.my_user_id = "2003"
        self.write("b.wrpl", start=1_700_000_000)
        self.assertEqual(self.scanner.scan_once(), 1)
        self.assertEqual(len(self.db.battles()), 2)

    def test_fills_the_start_time_of_old_battles(self):
        start = 1_700_000_000
        for i, name in enumerate(("a.wrpl", "copy of a.wrpl", "gone.wrpl")):
            path = self.write(name, start=start + i)
        self.scanner.scan_once()
        os.remove(path)
        mtime = self.db.file_state("copy of a.wrpl")["mtime"]
        os.utime(self.write("copy of a.wrpl", start=start), (mtime, mtime))     # unchanged for the scanner
        self.sql("UPDATE battles SET start_time = NULL, started_at = '2020-01-01 00:00:00'")
        self.sql("UPDATE files SET size = (SELECT size FROM files WHERE name = 'a.wrpl')")
        version = self.db.version()
        self.assertEqual(self.scanner.scan_once(), 0)
        self.assertNotEqual(self.db.version(), version)     # an open dashboard reloads
        rows = self.sql("SELECT start_time, started_at FROM battles ORDER BY start_time")
        self.assertEqual(rows, [(None, "2020-01-01 00:00:00"), (start, replay.local_time(start))])

    def test_fills_the_session_type_of_old_battles(self):
        self.write("here.wrpl", session_type=7)
        gone = self.write("gone.wrpl")
        self.scanner.scan_once()
        self.sql("UPDATE battles SET session_type = NULL")
        os.remove(gone)
        self.scanner.scan_once()
        self.assertEqual(sorted(self.sql("SELECT file, session_type FROM battles")), [("gone.wrpl", None), ("here.wrpl", 7)])

    def test_fills_the_details_of_old_battles(self):
        players = [fake.player(fake.ME, 31, assists=3, squad=1, auto_squad=False), fake.player("1002", 31, squad=1, auto_squad=False)]
        self.write("here.wrpl", players=players)
        gone = self.write("gone.wrpl", players=players)
        self.write("broken.wrpl", players=players)
        self.scanner.scan_once()
        os.remove(gone)
        self.sql("UPDATE battles SET replay_format = NULL, my_assists = NULL")
        self.sql("UPDATE players SET premade = NULL")
        ids, version, read = self.sql("SELECT id FROM battles"), self.db.version(), replay.read
        with mock.patch("wtbr.replay.read", side_effect=lambda path, me: read(path, me) if "here" in path else 1 / 0) as reads:
            self.scanner.scan_once()
            self.scanner.scan_once()
        self.assertEqual(reads.call_count, 2)               # the broken one is not read again on every scan
        self.assertNotEqual(self.db.version(), version)     # an open dashboard reloads
        self.assertEqual(self.sql("SELECT id FROM battles"), ids)
        self.assertEqual({b["file"]: (b["my_assists"], b["premade_mine"]) for b in self.db.battles()},
                         {"here.wrpl": (3, 2), "gone.wrpl": (None, None), "broken.wrpl": (None, None)})
        self.assertEqual(self.sql("SELECT COUNT(*) FROM players"), [(6,)])

    def test_new_replay_format_is_logged_once(self):
        for name in ("a.wrpl", "b.wrpl"):
            self.write(name, replay_format=999)
        logging.disable(logging.NOTSET)
        self.addCleanup(logging.disable, logging.CRITICAL)
        with self.assertLogs("wtbr.scanner", "WARNING") as logs:
            self.assertEqual(self.scanner.scan_once(), 2)
        self.assertEqual(len(logs.output), 1)
        self.assertIn("999", logs.output[0])

    def test_backup(self):
        self.write()
        self.scanner.scan_once()
        self.assertEqual(self.files("daily"), [])                 # off unless asked for
        Scanner(self.db, self.replays, backup_dir=self.dir, backup_keep=1).scan_once()
        self.assertEqual(len(self.files("daily")), 1)

    def test_failed_backup_does_not_stop_the_scan(self):
        self.write()
        self.assertEqual(Scanner(self.db, self.replays, backup_dir=self.path, backup_keep=1).scan_once(), 1)


class NamesTest(ReplaysTestCase):
    def setUp(self):
        super().setUp()
        self.scanner = Scanner(self.db, self.replays, names_language="english")
        self.now = 1_800_000_000
        self.names = {"other": "Other"}
        patch = mock.patch("wtbr.unitnames.fetch_maps", return_value={"avg_greece": "Attica"})
        self.fetch_maps = patch.start()
        self.addCleanup(patch.stop)

    def downloads(self, hours=0, error=None):
        """Number of downloads made after the next scan, so many hours later."""
        self.now += hours * 3600
        with mock.patch("wtbr.unitnames.fetch", return_value=self.names, side_effect=error) as fetch, \
                mock.patch("time.time", return_value=self.now):
            self.scanner.update_names()
        return fetch.call_count

    def test_downloads_only_for_an_unnamed_vehicle(self):
        self.assertEqual(self.downloads(), 0)               # no battles yet
        self.write()
        self.scanner.scan_once()
        self.names = {"tank_a": "Tank A"}
        version = self.db.version()
        self.assertEqual(self.downloads(), 1)
        self.assertNotEqual(self.db.version(), version)     # an open dashboard reloads
        self.assertEqual(self.db.unit_names(), self.names)

    def test_map_names(self):
        self.downloads()
        self.assertEqual(self.fetch_maps.call_count, 0)     # no battles yet
        self.write()
        self.scanner.scan_once()
        self.fetch_maps.side_effect = OSError("offline")
        version = self.db.version()
        self.downloads()
        self.downloads(hours=0.5)
        self.assertEqual((self.fetch_maps.call_count, self.db.map_names()), (1, {}))
        self.fetch_maps.side_effect = None
        self.downloads(hours=1)
        self.assertEqual(self.db.map_names(), {"avg_greece": "Attica"})
        self.assertNotEqual(self.db.version(), version)
        self.downloads(hours=100)
        self.assertEqual(self.fetch_maps.call_count, 2)     # every map has a name now
        self.sql("UPDATE battles SET level = 'avg_greece_snow'")
        self.assertEqual(self.db.unnamed_maps(), set())     # shown with the name of the normal map
        self.sql("UPDATE battles SET level = 'avg_new'")
        self.assertEqual(self.db.unnamed_maps(), {"avg_new"})

    def test_names_can_be_turned_off(self):
        self.write()
        self.scanner.scan_once()
        self.scanner.names_language = ""
        self.assertEqual((self.downloads(), self.fetch_maps.call_count), (0, 0))

    def test_icons_in_names_are_removed(self):
        names = ("\u2584M44", "\uf059B-17G", "\u25e2Mosquito\xa0F.Mk.II", "Strv 122B+", "F-86F-30 \u2585", "\u2584")
        self.db.save_unit_names({str(i): n for i, n in enumerate(names)})
        self.assertEqual(list(self.db.unit_names().values()),
                         ["M44", "B-17G", "Mosquito\xa0F.Mk.II", "Strv 122B+", "F-86F-30", "\u2584"])
        self.assertEqual(self.downloads(hours=100), 0)

    def test_vehicle_missing_from_the_datamine_is_tried_once_a_day(self):
        self.write()
        self.scanner.scan_once()
        self.assertEqual([self.downloads(h) for h in (0, 1, 22, 2, 1)], [1, 0, 0, 1, 0])
        self.scanner = Scanner(self.db, self.replays, names_language="english")
        self.assertEqual(self.downloads(), 0)               # a restart does not download again

    def test_failed_download_is_tried_again_in_an_hour(self):
        self.write()
        self.scanner.scan_once()
        self.assertEqual(self.downloads(error=OSError("offline")), 1)
        self.assertEqual(self.downloads(hours=0.5), 0)
        self.names = {}                                     # the file format has changed
        self.assertEqual(self.downloads(hours=1), 1)
        self.names = {"tank_a": "Tank A"}
        self.assertEqual(self.downloads(hours=1), 1)

    def test_off_by_default(self):
        self.write()
        self.scanner = Scanner(self.db, self.replays)
        self.scanner.scan_once()
        self.assertEqual(self.downloads(), 0)


class DatamineTest(unittest.TestCase):
    def fetch(self, function, language, *rows):
        text = "\n".join(['"<ID|readonly|noverify>";"<English>";"<Russian>";"<Ukrainian>"', *rows])
        with mock.patch("urllib.request.urlopen", return_value=io.BytesIO(text.encode())) as urlopen:
            return function(language), urlopen.call_args[0][0].full_url.rsplit("/", 1)[1]

    def test_vehicles(self):
        self.assertEqual(self.fetch(unitnames.fetch, "ukrainian", "tank_a_shop;A;;А", "tank_a_0;long;;", "tank_b_shop;B;;"),
                         ({"tank_a": "А", "tank_b": "B"}, "units.csv"))

    def test_maps(self):
        rows = ("KEEP_FIRST;;;", "location/avg_greece;Attica;Аттика;Аттика", "location/new;New;;")
        self.assertEqual(self.fetch(unitnames.fetch_maps, "ukrainian", *rows),
                         ({"avg_greece": "Аттика", "new": "New", **unitnames.OWN_MAPS["ukrainian"]}, "missions_locations.csv"))
        self.assertEqual(self.fetch(unitnames.fetch_maps, "english", *rows)[0], {"avg_greece": "Attica", "new": "New"})

    def test_russian_text_is_never_used(self):
        rows = ("location/a;Christmas Cologne;;Рождественский Кельн", "location/b;Northern Islands;;Северные острова",
                "location/c;Fulda Gap;;Фульдський прохід")
        self.assertEqual(self.fetch(unitnames.fetch_maps, "ukrainian", *rows)[0],
                         {"a": "Christmas Cologne", "b": "Northern Islands", "c": "Фульдський прохід", **unitnames.OWN_MAPS["ukrainian"]})

    def test_own_map_names(self):
        rows = ("location/avg_poland;Poland;;Польща", "location/avg_ardennes;Bulge;;Арденни", "location/avg_ardennes_snow;Bulge;;Арденни",
                "location/avg_soviet_suburban;Seversk-13;;Сіверськ-13", "location/avg_soviet_suburban_snow;Frozen;;Мороз",
                "location/avg_rheinland_snow;Christmas Cologne;;Рождественский Кельн")
        names = self.fetch(unitnames.fetch_maps, "Ukrainian", *rows)[0]
        self.assertEqual((names["avg_poland_snow"], names["avg_ardennes_snow"]), ("Польща (зима)", "Арденни (зима)"))
        self.assertEqual(names["avg_soviet_suburban_snow"], "Мороз")    # a name from the game goes first
        self.assertEqual(names["avg_rheinland_snow"], "Різдвяний Кельн")
        self.assertNotIn("avg_sector_montmedy_snow", names)             # the normal map has no name here
        names = self.fetch(unitnames.fetch_maps, "english", *rows)[0]
        self.assertEqual((names["avg_poland_snow"], names["avg_rheinland_snow"]), ("Poland (winter)", "Christmas Cologne"))
        self.assertEqual(self.fetch(unitnames.fetch_maps, "ukrainian")[0], {})      # an unreadable file is still noticed
        self.assertEqual(unitnames.WINTER.keys(), unitnames.COLUMNS.keys())
