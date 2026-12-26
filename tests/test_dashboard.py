"""The dashboard in a real browser, without a window. Skipped if there is no Chrome, Edge or Chromium."""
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

    def test_missed_battles(self):
        self.db.set_meta("missed_battles", '{"from": "2026-12-08 20:00", "to": "2026-12-11 20:00"}')
        self.assertIn("Battles between 2026-12-08 20:00 and 2026-12-11 20:00 may be missing", self.page()("missed"))

    def test_without_battles(self):
        text = self.page()
        self.assertIn("connected", text("conn"))
        self.assertEqual("Hide", text("missed"))        # hidden, there is only the button
        self.assertIn("No battles", text("results"))
        self.assertIn("No battles", text("by-br"))
