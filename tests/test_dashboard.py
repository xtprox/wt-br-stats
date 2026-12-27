"""The dashboard in a real browser, without a window. Skipped if there is no Chrome, Edge or Chromium."""
import csv
import io
import json
import os
import re
import shutil
import subprocess
import unittest
from html import unescape
from unittest import mock

from wtbr import replay, server

from . import fake_replay as fake
from .test_server import ServerTestCase


def find_browser():
    for name in ("google-chrome", "chromium", "chromium-browser", "chrome", "msedge"):
        if path := shutil.which(name):
            return path
    for folder in ("PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA"):
        for exe in (r"Google\Chrome\Application\chrome.exe", r"Microsoft\Edge\Application\msedge.exe"):
            path = os.path.join(os.environ.get(folder, ""), exe)
            if os.path.isfile(path):
                return path
    return None


BROWSER = find_browser()


# GitHub sets CI: there the test must fail instead of being skipped unnoticed
@unittest.skipUnless(BROWSER or os.environ.get("CI"), "needs Chrome, Edge or Chromium")
class DashboardTest(ServerTestCase):
    def page(self):
        """Text of the elements with an id, after the scripts have run."""
        self.assertIsNotNone(BROWSER, "no browser found")
        html = subprocess.run(
            [BROWSER, "--headless=new", "--disable-gpu", "--no-first-run", "--user-data-dir=" + os.path.join(self.dir, "browser"),
             "--virtual-time-budget=3000", "--dump-dom", "http://127.0.0.1:%d/" % self.port],
            capture_output=True, timeout=60, check=True).stdout.decode("utf-8")
        html = re.sub(r"<script.*?</script>", "", html, flags=re.S)

        def text(element):
            m = re.search(r'<(\w+)[^>]* id="%s".*?</\1>' % element, html, re.S)
            self.assertIsNotNone(m, "no #%s in %r" % (element, html[:500]))
            return " ".join(unescape(re.sub(r"<[^>]+>", " ", m[0])).split())
        return text

    def run_js(self, code):
        """The value returned by this code after the page has loaded its data. The page starts without a saved view."""
        script = """<pre id="js-result"></pre><script>load().then(async () => { %s })
            .catch(e => ({error: String(e)})).then(r => { $("#js-result").textContent = JSON.stringify(r); });</script></body>""" % code
        render = server.render_page
        with mock.patch.object(server, "render_page", lambda *args: render(*args).replace(b"</body>", script.encode())):
            return json.loads(self.page()("js-result"))

    def test_share_cell(self):
        """The share is an element of its own, so that it lines up in the column, and an empty group is dimmed."""
        some, none = self.run_js("return [shareCell(5, 9), shareCell(0, 9)]")
        self.assertIn('5 <span class="share">56%</span>', some)
        self.assertNotIn("zero", some)
        self.assertIn('<span class="zero">0 <span class="share">0%</span>', none)

    def test_calculations(self):
        """Functions of the page on made-up battles, without the database."""
        result = self.run_js("""
            const at = (started_at, time_played = 600) => ({started_at, time_played});
            const place = (...v) => medianPlace(v.map(my_place => ({my_place})));
            const fight = (my_kills, my_deaths, br_kd = {}) => ({my_kills, my_deaths, my_br: 11.3, br_kd});
            return {
              // 89, 90 and 91 minutes after the end of the previous battle, which lasted 10 minutes
              sessions: withSessions([at("2026-12-18 20:00:00"), at("2026-12-18 21:39:00"), at("2026-12-18 23:19:00"),
                at("2026-12-19 01:00:00")]).map(b => [b.session, b.session_start]),
              places: [place(), place(null), place(3), place(5, 1, 2), place(10, 9, null), place(4, 1, 2, 3)],
              ranges: [[0, 10], [5, 10], [10, 10], [50, 100]].map(([k, n]) => shareRange(k, n)),
              kd: [kd([fight(3, 2), fight(2, 0)]), kd([fight(3, 0)]), kd([])],
              peers: [peersKd([fight(9, 9, {"11.3": [3, 4], "12.0": [9, 1]}), fight(9, 9, {"11.0": [9, 1]})]), peersKd([])],
              axis: [0, 1, 5, 6, 10, 11, 25, 26, 62, 251].map(axisStep),
              missions: ["greece_Dom", "finland_Conq3", "x_Bttl", "spain_alt_BfD_norespawn", "Dom_new", ""].map(mission => missionType({mission})),
              mode: [[], ["air", "ground", "ground"]].map(modes => { ALL = modes.map(mode => ({mode})); return defaultMode(); }),
            };""")
        first, last = "2026-12-18 20:00:00", "2026-12-19 01:00:00"
        self.assertEqual(result["sessions"], [[1, first], [1, first], [1, first], [2, last]])
        self.assertEqual(result["places"], ["-", "-", "3", "2", "9.5", "2.5"])
        self.assertEqual(result["ranges"], [[0, 28], [24, 76], [72, 100], [40, 60]])
        self.assertEqual(result["kd"], ["2.50", "-", "-"])
        self.assertEqual(result["peers"], ["0.75", "-"])
        self.assertEqual(result["axis"], [1, 1, 1, 2, 2, 5, 5, 10, 20, 100])
        self.assertEqual(result["missions"], ["dom", "conq", "bttl", "air", "other", "other"])
        self.assertEqual(result["mode"], ["all", "ground"])

    def test_filters_sorting_and_csv(self):
        air = [fake.player(fake.ME, 40, units=[('plane, "fast"', "fighter")], kills=7), fake.player("2001", 40, team=2)]
        day = 1_700_000_000
        for i, options in enumerate(({"status": "fail"}, {"status": None}, {"players": air})):
            fake.write(self.scanner.replays_dir, "%d.wrpl" % i, start=day + i * 86400, **options)
        self.scanner.scan_once()
        self.db.set_alias(next(s["key"] for s in self.db.setups() if s["mode"] == "air"), "=mine; \u0416")
        result = self.run_js("""
            const set = (name, value) => { $("#f-" + name).value = value; $("#f-" + name).dispatchEvent(new Event("change")); };
            const files = () => sortedBattles(filtered()).map(b => b.file);
            const out = {mode: $("#f-mode").value, ground: files()};
            set("result", "loss"); out.loss = files();
            set("result", "unknown"); out.unknown = files();
            $("#f-reset").click(); out.reset = files();
            set("mode", "all"); out.all = files();
            set("from", ALL.find(b => b.file === "1.wrpl").started_at.slice(0, 10)); out.from = files();
            set("to", $("#f-from").value); out.fromTo = files();
            $("#f-reset").click(); set("mode", "all");
            $('#battles [data-k="my_kills"]').click(); out.kills = sortedBattles(filtered()).map(b => b.my_kills);
            $('#battles [data-k="my_kills"]').click(); out.killsUp = sortedBattles(filtered()).map(b => b.my_kills);
            set("mode", "air"); out.csv = battlesCsv(filtered());
            return out;""")
        self.assertEqual(result["mode"], "ground")      # the most played one
        ground = ["#2026.12.18 20.00.00.wrpl", "1.wrpl", "0.wrpl"]      # newest first
        self.assertEqual((result["ground"], result["reset"]), (ground, ground))
        self.assertEqual((result["loss"], result["unknown"]), (["0.wrpl"], ["1.wrpl"]))
        self.assertCountEqual(result["all"], ground + ["2.wrpl"])
        self.assertCountEqual(result["from"], ["#2026.12.18 20.00.00.wrpl", "1.wrpl", "2.wrpl"])
        self.assertEqual(result["fromTo"], ["1.wrpl"])
        self.assertEqual((result["kills"], result["killsUp"]), ([7, 5, 5, 5], [5, 5, 5, 7]))
        [row] = csv.DictReader(io.StringIO(result["csv"]))
        self.assertEqual((row["setup_name"], row["vehicles"], row["my_br"], row["difference"], row["kills"], row["replay_file"]),
                         ("=mine; \u0416", 'plane, "fast"', "14.3", "0.0", "7", "2.wrpl"))

    def test_tabs(self):
        self.scanner.scan_once()
        visible, after_click, after_key, saved = self.run_js("""
            const shown = () => [...document.querySelectorAll(".panel")].filter(x => x.offsetHeight).map(x => x.id);
            const first = shown();
            $("#tab-battles").click();
            const second = shown();
            $("#tab-battles").dispatchEvent(new KeyboardEvent("keydown", {key: "ArrowLeft"}));
            return [first, second, shown(), JSON.parse(localStorage.getItem("view")).tab];""")
        self.assertEqual((visible, after_click, after_key), (["panel-overview"], ["panel-battles"], ["panel-teams"]))
        self.assertEqual(saved, "tab-teams")

    def test_all_sessions(self):
        day = 1_700_000_000
        for i in range(32):
            fake.write(self.scanner.replays_dir, "%d.wrpl" % i, start=day + i * 86400)
        self.scanner.scan_once()
        last, every, few, saved, dist = self.run_js("""
            const n = selector => document.querySelectorAll("#sessions " + selector).length;
            const shown = () => [n("[data-tip]"), n(".area"), n(".stripe"), $("#sess-note").textContent, $('[aria-pressed="true"][data-range]').dataset.range];
            const last = shown();
            $('[data-range="all"]').click();
            const every = shown();
            $("#f-to").value = ALL[8].started_at.slice(0, 10); render();
            return [last, every, [...shown(), $("#sessions").textContent.includes("The trend starts at 10 battles")],
              JSON.parse(localStorage.getItem("view")).sessions, $('[aria-pressed="true"][data-kind]').dataset.kind];""")
        note = "share of battles, dashed: average of all %d"
        self.assertEqual(last, [30, 0, 0, "last 30, share of battles", "last"])
        self.assertEqual(every, [0, 4, 33, note % 33, "all"])       # with the one of ServerTestCase
        self.assertEqual(few, [0, 0, 9, note % 9, "all", True])
        self.assertEqual((saved, dist), ("all", "bar"))

    def test_trend(self):
        """10 battles as top BR, then 30 full uptiers: the areas are shares of the last 30 battles."""
        areas, tips, keys = self.run_js("""
            const bs = [...Array(40).keys()].map(i => ({started_at: "2026-12-18 20:00:00", session: 1, delta_steps: i < 10 ? 0 : 3}));
            const box = document.createElement("div");
            document.body.append(box);
            box.innerHTML = "<svg>" + trendAreas(bs, {pl: 0, pt: 0, iw: 400, ih: 300}, COLORS()) + "</svg>";
            const top = [...box.querySelectorAll(".area")][0].getAttribute("points").split(" ").map(p => p.split(",").map(Number)).slice(32);
            bindTrendTips(box, bs);
            const hit = box.querySelector(".hit"), at = () => Number(hit.getAttribute("aria-valuenow"));
            const press = key => { hit.dispatchEvent(new KeyboardEvent("keydown", {key})); return at(); };
            return [Object.fromEntries(top), [8, 19, 39].map(i => tipText(trendTip(bs, i))),
              [at(), press("ArrowRight"), press("ArrowLeft"), press("Home"), press("ArrowLeft"), press("End")]];""")
        # the border of the lowest area: 100% at battle 10, 10 of 20, 10 of 30, then the first ones leave the window
        self.assertEqual([areas[x] for x in ("90", "100", "200", "300", "350", "400")], [0, 0, 150, 200, 250, 300])
        self.assertEqual(tips[0], "2026-12-18 20:00 · 0.0 (top BR)")
        self.assertIn("This battle and the 19 before it:, +1.0 (full uptier): 10 (50%)", tips[1])
        self.assertIn("This battle and the 29 before it:, +1.0 (full uptier): 30 (100%)", tips[2])
        self.assertEqual(keys, [40, 40, 39, 1, 1, 40])

    def test_shows_a_battle(self):
        self.scanner.scan_once()
        text = self.page()
        self.assertIn("connected", text("conn"))
        self.assertIn("#2026.12.18 20.00.00.wrpl", text("status"))      # drawn last, so nothing before it failed
        self.assertIn("+0.7 1 1 100% 0 0% 0 0% 21-100% 2.50 1", text("results"))
        self.assertIn("enemy team 1 1 100%", text("balance-top"))
        self.assertIn("equal 1 1 100%", text("balance-squads"))
        self.assertIn("Score 900 900 900", text("mine"))
        self.assertIn("game %s" % replay.TESTED_GAME, text("tested-game"))
        self.assertIn("USSR 11.3", text("setups"))
        self.assertIn("+0.67 1 100% 2.50", text("setups"))
        self.assertIn("greece", text("maps"))
        self.assertIn("tank_a Germany 1 100% 2.0", text("vehicles"))
        self.assertRegex(text("battles"), r"greece ground USSR 11\.3 · tank_a 11\.3 11\.0-12\.0 \+0\.7 2 / 5 2 / 5 win 5 2 1 / 2$")

    def test_groups_by_br(self):
        def battle(hour, rank, top, units=(("tank_a", "medium_tank"),), status="success", count=1):
            for i in range(count):
                fake.write(self.scanner.replays_dir, "#2026.12.19 %02d.%02d.00.wrpl" % (hour, i), status=status, players=[
                    fake.player(fake.ME, rank, units=units, kills=3, deaths=1), fake.player("1002", rank, kills=1, deaths=2),
                    fake.player("2001", top, team=2, kills=9, deaths=1)])
        battle(10, 30, 33, count=6)
        battle(11, 30, 33, status="fail", count=4)
        battle(12, 30, 30, units=(("tank_b", "medium_tank"),), count=2)
        battle(13, 31, 31)
        self.scanner.scan_once()
        text = self.page()
        # 11.3 is this battle and the one of ServerTestCase, 11.0 has two setups
        self.assertRegex(text("by-br"), r"11\.3 2 1 50% 0 0% 1 50% 0 0% \+0\.33 2 100% 2\.67 "
                                        r"11\.0 12 2 17% 0 0% 0 0% 10 83% \+0\.83 8 67% 3\.00$")
        self.assertIn("+1.0 (full uptier) 10 6 60% 4 40% 0 0% 31-83% 3.00", text("results"))
        # others at your BR: 13 kills and 26 deaths of the teammates, 9 * 3 and 3 of the enemies in the battles of equals
        self.assertIn("2.93 your K/D, others at your BR: 1.38", text("tiles"))

    def test_round_axis_numbers(self):
        for i in range(12):
            fake.write(self.scanner.replays_dir, "#2026.12.19 14.%02d.00.wrpl" % i)
        self.scanner.scan_once()
        self.assertTrue(self.page()("dist").startswith("0 5 10 15 "))       # for 13 battles, with the one of ServerTestCase

    def test_long_battles_table(self):
        self.scanner.scan_once()
        columns = ", ".join(r[1] for r in self.sql("PRAGMA table_info(battles)") if r[1] not in ("id", "file", "start_time"))
        self.sql("WITH RECURSIVE n(i) AS (SELECT 1 UNION ALL SELECT i + 1 FROM n WHERE i < 249) "
                 "INSERT INTO battles(file, %s) SELECT 'copy ' || i, %s FROM battles, n" % (columns, columns))
        text = self.page()
        self.assertEqual(text("battles").count("greece"), 200)
        self.assertEqual(text("more"), "Show more, 50 left")
        self.assertTrue(text("tiles").startswith("250 battles"))        # everything else covers all of them

    def test_maps_are_grouped_by_mission(self):
        for i, mission in enumerate(("greece_Conq1", "greece_Conq3", "poland_Dom", "x_BfD_norespawn", "Dom_new")):
            fake.write(self.scanner.replays_dir, "#2026.12.19 14.%02d.00.wrpl" % i, mission=mission)
        self.scanner.scan_once()
        maps = self.page()("maps")
        self.assertEqual(re.findall(r"▸ ([A-Z][a-z ]+?) (\d)", maps), [("Conquest", "2"), ("Domination", "2"), ("Air battle", "1"), ("Other", "1")])
        self.assertNotIn("greece", maps)        # shown after a click

    def test_map_names(self):
        for i, level in enumerate(("avg_greece", "avg_greece_snow", "avg_aaa", "avg_zzz")):
            fake.write(self.scanner.replays_dir, "#2026.12.19 14.%02d.00.wrpl" % i, level="levels/%s.bin" % level)
        self.scanner.scan_once()
        self.db.save_map_names({"avg_greece": "Attica", "avg_aaa": "Zulu"})
        result = self.run_js("""
            sortCol = "level"; sortDir = 1;
            const sorted = sortedBattles(filtered()).map(b => mapName(b.level));
            DATA.maps.avg_greece_snow = "Attica"; const same = mapName("avg_greece_snow");
            DATA.maps.avg_greece_snow = "Christmas"; const own = mapName("avg_greece_snow");
            return {sorted: [...new Set(sorted)], same, own, table: $("#battles").textContent, maps: $("#maps").textContent,
                    csv: battlesCsv(filtered())};""")
        self.assertEqual(result["sorted"], ["Attica", "Attica (winter)", "Zulu", "zzz"])
        self.assertEqual((result["same"], result["own"]), ("Attica (winter)", "Christmas"))
        for name in ("Attica (winter)", "Zulu", "zzz"):
            self.assertIn(name, result["table"])
            self.assertIn(name, result["maps"])
        self.assertIn(",avg_greece_snow,Christmas,", result["csv"])

    def test_missed_battles(self):
        self.db.set_meta("missed_battles", '{"from": "2026-12-08 20:00", "to": "2026-12-11 20:00"}')
        self.assertIn("Battles between 2026-12-08 20:00 and 2026-12-11 20:00 may be missing", self.page()("missed"))

    def test_new_release(self):
        self.db.set_meta("latest_release", "v1.3.0")
        shown, link, hidden, next_one = self.run_js("""
            const el = $("#release"), first = el.hidden ? "" : el.querySelector("span").textContent;
            el.querySelector("button").click();
            const hidden = el.hidden;
            drawRelease({new_release: "1.4.0"});
            return [first, el.querySelector("a").href, hidden, el.hidden];""")
        self.assertEqual(shown, "Version 1.3.0 of the app is available, you have 1.2.3.")
        self.assertEqual(link, "https://github.com/xtprox/wt-br-stats/releases/latest")
        self.assertEqual((hidden, next_one), (True, False))

    def test_without_battles(self):
        text = self.page()
        self.assertIn("connected", text("conn"))
        self.assertEqual("Hide", text("missed"))        # hidden, there is only the button
        self.assertEqual("Open the release page Hide", text("release"))     # the same
        self.assertIn("No battles", text("results"))
        self.assertIn("No battles", text("by-br"))
