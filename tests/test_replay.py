import glob
import os
import struct
import tempfile
import unittest

from wtbr import blk, replay

from . import fake_replay as fake


class BlkTest(unittest.TestCase):
    def test_all_value_types(self):
        tree = {"text": "hello", "same_text": "text", "int": -5, "big": 2**40, "float": 0.5, "yes": True, "no": False,
                "f2": [0.5, 1.5], "f3": [0.5] * 3, "f4": [0.5] * 4, "f12": [0.5] * 12, "i2": [1, -2], "i3": [1, 2, 3],
                "block": {"inner": {"deep": 1}}, "empty": {}, "repeated": [{"a": 1}, {"a": 2}], "words": ["x", "y", "z"]}
        self.assertEqual(blk.to_dict(blk.parse(fake.encode_blk(tree))), tree)

    def test_rejects_other_formats(self):
        for data in (b"", b"\x02abc", b"\xff" * 50):
            with self.subTest(data=data[:4]), self.assertRaises(blk.BlkError):
                blk.parse(data)

    def test_rejects_endless_nesting(self):
        # one block that names itself as its own child
        with self.assertRaises(blk.BlkError):
            blk.parse(b"\x01\x00\x00\x01\x00\x00" + b"\x00\x00\x01\x00")


class ReplayTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = tmp.name

    def read(self, my_user_id=None, **kw):
        return replay.read(fake.write(self.dir, **kw), my_user_id)

    def test_br(self):
        for rank, br in ((0, 1.0), (1, 1.3), (2, 1.7), (3, 2.0), (31, 11.3), (33, 12.0)):
            self.assertEqual(replay.rank_to_br(rank), br)

    def test_battle(self):
        b = self.read()
        self.assertLessEqual({
            "file": "#2026.12.18 20.00.00.wrpl", "started_at": "2026-12-18 19:50:00", "level": "avg_greece",
            "mission": "greece_Dom", "session_type": 0x20, "mode": "ground", "result": "win", "time_played": 600,
            "my_user_id": fake.ME, "country": "ussr", "my_br": 11.3, "battle_br": 12.0, "battle_min_br": 11.0,
            "delta_steps": 2, "delta": "+0.7", "players_count": 5, "players_above": 2, "players_top": 2,
            "my_kills": 5, "my_deaths": 2, "my_score": 900}.items(), {k: v for k, v in b.items() if k not in ("units", "players")}.items())
        self.assertEqual([p["is_me"] for p in b["players"]], [True, False, False, False, False])
        for p in b["players"]:
            self.assertFalse({"user_id", "name", "clan"} & p.keys())
        self.assertEqual(b["units"], [{"unit": "tank_a", "type": "medium_tank", "br": 11.3, "rank": 7}])

    def test_difference(self):
        for other, steps, delta in ((28, 0, "0.0"), (31, 0, "0.0"), (32, 1, "+0.3"), (33, 2, "+0.7"), (34, 3, "+1.0")):
            with self.subTest(other=other):
                b = self.read(players=[fake.player(fake.ME, 31), fake.player("2001", other, team=2)])
                self.assertEqual((b["delta_steps"], b["delta"]), (steps, delta))

    def test_result(self):
        for status, result in (("success", "win"), ("fail", "loss"), (None, "unknown")):
            with self.subTest(status=status):
                self.assertEqual(self.read(status=status)["result"], result)

    def test_mode(self):
        for types, mode in ((["fighter"], "air"), (["fighter", "SPAA"], "ground"), (["heavy_tank"], "ground"),
                            (["destroyer"], "naval"), (["fighter", "torpedo_boat"], "naval"), (["tank_destroyer"], "ground")):
            with self.subTest(types=types):
                units = [("unit%d" % i, t) for i, t in enumerate(types)]
                self.assertEqual(self.read(players=[fake.player(fake.ME, 31, units=units)])["mode"], mode)

    def test_own_numbers(self):
        b = self.read(replay_format=5, players=[fake.player(fake.ME, 31, assists=3, captureZone=1, missileEvades=4, shellIntgerceptions=2)])
        self.assertEqual([b[k] for k in ("replay_format", "my_assists", "my_captures", "my_missile_evades", "my_shell_intercepts")],
                         [5, 3, 1, 4, 2])

    def test_premade_squads(self):
        def premade(*squads):
            players = [fake.player(fake.ME if i == 0 else str(2000 + i), 31, team=team, squad=squad, auto_squad=auto)
                       for i, (team, squad, auto) in enumerate(squads)]
            return [p["premade"] for p in self.read(players=players)["players"]]
        self.assertEqual(premade((1, 7, True), (1, 7, True)), [False, False])       # made by the matchmaker
        self.assertEqual(premade((1, 7, False), (1, 7, False), (2, 8, False)), [True, True, False])     # the last one is alone
        self.assertEqual(premade((1, 7, False), (2, 7, False)), [False, False])     # the same number in another team

    def test_premade_is_unknown_without_the_squad_fields(self):
        tree = fake.results(fake.default_players())
        for p in tree["uiScriptsData"]["playersInfo"].values():
            del p["auto_squad"]
        self.assertEqual({p["premade"] for p in self.read(block=fake.encode_blk(tree))["players"]}, {None})

    def test_another_account(self):
        b = self.read(my_user_id="2003")
        self.assertEqual((b["my_user_id"], b["my_br"], b["country"]), ("2003", 11.0, "usa"))

    def test_start_time(self):
        start = 1_700_000_000
        for name in ("#2026.12.18 20.00.00.wrpl", "renamed.wrpl"):
            with self.subTest(name):
                b = self.read(name=name, start=start)
                self.assertEqual((b["start_time"], b["started_at"]), (start, replay.local_time(start)))

    def test_start_time_missing_from_the_header(self):
        # the name and mtime are the end of the battle, which took 600 s
        for start in (0, 5, 2**32 - 1):
            with self.subTest(start=start):
                b = self.read(start=start)
                self.assertEqual((b["start_time"], b["started_at"]), (None, "2026-12-18 19:50:00"))
        path = fake.write(self.dir, name="renamed.wrpl")
        os.utime(path, (1_700_000_600,) * 2)
        self.assertEqual(replay.read(path)["started_at"], replay.local_time(1_700_000_000))

    def test_battle_still_running(self):
        with self.assertRaises(replay.NotReady):
            self.read(block=b"")

    def test_unsupported(self):
        for name, kw in {"no players": {"players": []}, "unknown account": {"my_user_id": "9"}}.items():
            with self.subTest(name), self.assertRaises(replay.Unsupported):
                self.read(**kw)
        path = os.path.join(self.dir, "text.wrpl")
        with open(path, "wb") as f:
            f.write(b"not a replay" * 200)
        with self.assertRaises(replay.Unsupported):
            replay.read(path)
        self.assertIsNone(replay.header(path))

    def test_changed_format_is_an_error_not_unsupported(self):
        # Unsupported replays are skipped silently, but the dashboard has to report a format change
        with self.assertRaises(Exception) as cm:
            self.read(block=b"\xff" * 100)
        self.assertNotIsInstance(cm.exception, (replay.Unsupported, replay.NotReady))

    def test_header(self):
        self.assertEqual(replay.header(fake.write(self.dir, session_type=7, start=1_700_000_000)), (7, 1_700_000_000))
        self.assertEqual(replay.header(fake.write(self.dir)), (0x20, None))


@unittest.skipUnless(os.environ.get("WTBR_TEST_REPLAYS"), "WTBR_TEST_REPLAYS is not set to a folder with real replays")
class RealReplaysTest(unittest.TestCase):
    def test_real_replays(self):
        files = glob.glob(os.path.join(os.environ["WTBR_TEST_REPLAYS"], "*.wrpl"))
        self.assertTrue(files, "no replays in the folder")
        read = 0
        for path in files:
            with self.subTest(os.path.basename(path)):
                try:
                    b = replay.read(path)
                except (replay.NotReady, replay.Unsupported):
                    continue
                read += 1
                self.assertIn(b["delta_steps"], range(4))
                self.assertLessEqual(b["battle_br"] - b["battle_min_br"], 1.01)
                self.assertIsNotNone(b["start_time"])
                self.assertIn(b["replay_format"], replay.KNOWN_FORMATS)
        self.assertGreater(read, 0)
