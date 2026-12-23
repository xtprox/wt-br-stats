import os
import sqlite3
import tempfile
import unittest
from contextlib import closing
from datetime import datetime, timedelta
from unittest import mock

from wtbr import db as dbmod, replay

from . import fake_replay as fake


class DbTestCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = tmp.name
        self.path = os.path.join(self.dir, "t.sqlite")

    def sql(self, query, path=None):
        with closing(sqlite3.connect(path or self.path)) as c:
            rows = c.execute(query).fetchall()
            c.commit()
            return rows

    def battle(self, **kw):
        return replay.read(fake.write(self.dir, **kw))

    def files(self, part):
        return sorted(f for f in os.listdir(self.dir) if part in f)


class DatabaseTest(DbTestCase):
    def setUp(self):
        super().setUp()
        self.db = dbmod.Database(self.path)

    def test_battle(self):
        self.db.save_battle(self.battle())
        [b] = self.db.battles()
        self.assertEqual((b["my_br"], b["battle_br"], b["delta"], b["result"]), (11.3, 12.0, "+0.7", "win"))
        self.assertEqual(b["enemies"], {"germany": 2, "usa": 1})
        self.assertEqual(b["player_brs"], {"12.0": 2, "11.3": 1, "11.0": 2})
        with open(self.path, "rb") as f:
            self.assertNotIn(b"player_", f.read())     # the nicknames of the made-up replay
        [s] = self.db.setups()
        self.assertEqual((s["key"], s["battles"], s["units"][0]["unit"]), (b["setup_key"], 1, "tank_a"))

    def test_numbers_of_the_teams(self):
        self.db.save_battle(self.battle(players=[
            fake.player(fake.ME, 31, kills=9, deaths=1, score=500), fake.player("1002", 33, score=900), fake.player("1003", 33, score=500),
            fake.player("2001", 33, team=2, score=999, kills=2, deaths=1, squad=1, auto_squad=False),
            fake.player("2002", 31, team=2, kills=1, deaths=4, squad=1, auto_squad=False)]))
        [b] = self.db.battles()
        self.assertEqual([b[k] for k in dbmod.TEAM_NUMBERS], [3, 2, 2, 1, 0, 2])
        self.assertEqual(b["br_kd"], {"12.0": [2, 1], "11.3": [1, 4]})      # without the user
        self.sql("UPDATE players SET premade = NULL")
        self.assertIsNone(self.db.battles()[0]["premade_enemy"])

    def test_enemy_units(self):
        tank, plane = ("tank_a", "medium_tank"), ("plane_b", "fighter")
        self.db.save_battle(self.battle(players=[
            fake.player(fake.ME, 31), fake.player("1002", 31, units=(plane,)),      # the own team is not counted
            fake.player("2001", 31, team=2, country="usa", units=(tank, plane)),
            fake.player("2002", 31, team=2, country="usa", units=(tank, tank)),     # one player, one vehicle
            fake.player("2003", 31, team=2, country="germany", units=(tank,))]))
        data = self.db.enemy_units()
        [(battle, counts)] = data["battles"].items()
        self.assertEqual(battle, self.db.battles()[0]["id"])
        self.assertEqual({data["units"][i]: n for i, n in counts.items()},
                         {("usa", "tank_a"): 2, ("usa", "plane_b"): 1, ("germany", "tank_a"): 1})

    def test_saving_again_replaces_the_battle_and_keeps_the_alias(self):
        v0 = self.db.version()
        self.db.save_battle(self.battle(status="fail"))
        v1 = self.db.version()
        self.db.set_alias(self.db.setups()[0]["key"], "  favorite ")
        self.db.save_battle(self.battle())
        self.assertEqual([b["result"] for b in self.db.battles()], ["win"])
        self.assertEqual(self.sql("SELECT COUNT(*) FROM players"), [(5,)])
        self.assertEqual(self.db.setups()[0]["alias"], "favorite")
        self.assertEqual(len({v0, v1, self.db.version()}), 3)     # the dashboard reloads after each of them

    def test_setup_keeps_the_br_of_its_newest_battle(self):
        for day, rank in ((10, 31), (20, 33), (15, 31)):    # the game raised the BR, then an older replay is read
            self.db.save_battle(self.battle(name="#2026.12.%d 20.00.00.wrpl" % day, players=[fake.player(fake.ME, rank)]))
        [s] = self.db.setups()
        self.assertEqual((s["br"], s["units"][0]["br"], s["battles"]), (12.0, 12.0, 3))
        self.assertEqual([b["my_br"] for b in self.db.battles()], [11.3, 11.3, 12.0])

    def test_setup_key(self):
        a, b = {"unit": "a"}, {"unit": "b"}
        key = dbmod.setup_key("ussr", "ground", [a, b])
        self.assertEqual(key, dbmod.setup_key("ussr", "ground", [b, a]))
        self.assertNotEqual(key, dbmod.setup_key("ussr", "ground", [a]))
        self.assertNotEqual(key, dbmod.setup_key("usa", "ground", [a, b]))

    def test_last_file_is_the_newest_one(self):
        self.db.mark_file("new", 1, 200, "ok")
        self.db.mark_file("old", 1, 100, "ok")
        self.db.mark_file("broken", 1, 300, "error")
        self.assertEqual(self.db.meta()["last_file"], "new")


class MigrationTest(DbTestCase):
    def old_database(self):
        """Version 0, as created before migrations existed, with one battle."""
        with closing(sqlite3.connect(self.path)) as c:
            c.executescript(dbmod.SCHEMA)
            c.execute("INSERT INTO battles(file, started_at, my_br, battle_br, battle_min_br, delta_steps, delta) "
                      "VALUES ('f', '2026-01-01', 1, 1, 1, 0, '0.0')")
            c.commit()

    def structure(self, path):
        return {t: self.sql("PRAGMA table_info(%s)" % t, path) for t, in
                self.sql("SELECT name FROM sqlite_master WHERE type = 'table'", path)}

    def test_new_database(self):
        dbmod.Database(self.path)
        self.assertEqual(self.sql("PRAGMA user_version"), [(len(dbmod.MIGRATIONS),)])
        self.assertEqual(self.files("backup"), [])

    def test_upgrade(self):
        self.old_database()
        db = dbmod.Database(self.path)
        self.assertEqual([b["file"] for b in db.battles()], ["f"])
        new = os.path.join(self.dir, "new.sqlite")
        dbmod.Database(new)
        self.assertEqual(self.structure(self.path), self.structure(new))
        [backup] = self.files("backup")
        self.assertRegex(backup, r"^t\.backup-\d{8}-\d{6}\.sqlite$")
        self.assertEqual(self.sql("PRAGMA user_version", os.path.join(self.dir, backup)), [(0,)])
        self.assertEqual(self.sql("SELECT file FROM battles", os.path.join(self.dir, backup)), [("f",)])
        dbmod.Database(self.path)
        self.assertEqual(self.files("backup"), [backup])          # nothing to upgrade, no new copy

    def test_upgrade_turns_the_end_of_a_battle_into_its_start(self):
        self.old_database()
        self.sql("UPDATE battles SET started_at = '2026-12-19 00:05:00', time_played = 600")
        dbmod.Database(self.path)
        self.assertEqual(self.sql("SELECT started_at, start_time FROM battles"), [("2026-12-18 23:55:00", None)])

    def test_failed_upgrade_changes_nothing(self):
        self.old_database()
        before = self.structure(self.path)
        bad = dbmod.MIGRATIONS + [("CREATE TABLE extra(a)", "ALTER TABLE missing ADD COLUMN a")]
        with mock.patch.object(dbmod, "MIGRATIONS", bad), self.assertRaises(sqlite3.Error):
            dbmod.Database(self.path)
        self.assertEqual(self.structure(self.path), before)
        self.assertEqual(self.sql("PRAGMA user_version"), [(0,)])

    def test_upgrade_removes_player_identities(self):
        with closing(sqlite3.connect(self.path)) as c:
            c.executescript(dbmod.SCHEMA)
            c.execute("INSERT INTO battles(id, file, started_at, my_user_id, my_br, battle_br, battle_min_br, delta_steps, "
                      "delta) VALUES (1, 'f', '2026-01-01', '555000111', 1, 1, 1, 0, '0.0')")
            c.executemany("INSERT INTO players(battle_id, user_id, name, clan, team, country) VALUES (1,?,?,?,?,?)",
                          [("555000111", "OwnNick", "OWNCLAN", 1, "ussr")]
                          + [("7770%05d" % i, "SecretNick%d" % i, "SECRETCLAN", 2, "usa") for i in range(200)])
            c.commit()
        db = dbmod.Database(self.path)
        self.assertEqual(db.battles()[0]["enemies"], {"usa": 200})
        self.assertEqual(self.sql("SELECT COUNT(*), SUM(is_me) FROM players"), [(201, 1)])
        with open(self.path, "rb") as f:
            data = f.read()
        for secret in (b"SecretNick", b"SECRETCLAN", b"777000", b"OwnNick"):
            self.assertNotIn(secret, data)

    def test_rebuilding_a_table_keeps_the_rows_that_refer_to_it(self):
        dbmod.Database(self.path).save_battle(self.battle())
        rebuild = dbmod.MIGRATIONS + [("CREATE TABLE b2 AS SELECT * FROM battles", "DROP TABLE battles",
                                       "ALTER TABLE b2 RENAME TO battles")]
        with mock.patch.object(dbmod, "MIGRATIONS", rebuild):
            dbmod.Database(self.path)
        self.assertEqual(self.sql("SELECT COUNT(*) FROM players"), [(5,)])

    def test_newer_database_is_refused(self):
        dbmod.Database(self.path)
        self.sql("PRAGMA user_version = 99")
        with self.assertRaises(dbmod.SchemaError):
            dbmod.Database(self.path)
        self.assertEqual(self.sql("PRAGMA user_version"), [(99,)])


class DailyBackupTest(DbTestCase):
    def setUp(self):
        super().setUp()
        self.db = dbmod.Database(self.path)
        self.copies = os.path.join(self.dir, "copies")
        self.day = datetime(2026, 12, 1)
        patch = mock.patch.object(dbmod, "datetime")
        patch.start().now.side_effect = lambda: self.day
        self.addCleanup(patch.stop)

    def backup(self, new_battle=True, keep=3):
        if new_battle:
            self.db.save_battle(self.battle())
        return self.db.daily_backup(self.copies, keep)

    def days(self):
        return [f[len("t.daily-202612"):-len(".sqlite")] for f in sorted(os.listdir(self.copies))]

    def test_empty_database(self):
        self.assertIsNone(self.backup(new_battle=False))

    def test_once_a_day_and_only_after_new_battles(self):
        self.assertIsNotNone(self.backup())
        self.assertIsNone(self.backup())
        self.day += timedelta(1)
        self.assertIsNotNone(self.backup(new_battle=False))       # the second battle came after the first copy
        self.day += timedelta(1)
        self.assertIsNone(self.backup(new_battle=False))
        self.assertEqual(self.days(), ["01", "02"])

    def test_only_old_daily_copies_are_deleted(self):
        os.mkdir(self.copies)
        others = ["t.backup-20200101-000000.sqlite", "t.daily-notes.sqlite", "other.daily-20200101.sqlite"]
        for name in others:
            open(os.path.join(self.copies, name), "w").close()
        for _ in range(5):
            self.backup()
            self.day += timedelta(1)
        self.assertEqual(sorted(os.listdir(self.copies)),
                         sorted(others + ["t.daily-202612%s.sqlite" % d for d in ("03", "04", "05")]))

    def test_damaged_database_does_not_replace_good_copies(self):
        self.backup(keep=1)
        self.day += timedelta(1)
        with mock.patch.object(self.db, "_copy_to", return_value="broken page"), self.assertRaises(sqlite3.Error):
            self.backup(keep=1)
        self.assertEqual(self.days(), ["01"])
