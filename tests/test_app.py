"""Config, commands, the log file and translations."""
import contextlib
import io
import logging
import os
import re
import sys
import threading
from pathlib import Path
from unittest import mock

import wtbr_exe
from wtbr import __main__ as app, config, i18n

from . import fake_replay as fake
from .test_db import DbTestCase

PAGE = Path(config.ROOT, "wtbr", "static", "index.html").read_text(encoding="utf-8")


class ConfigTest(DbTestCase):
    def load(self, text):
        path = Path(self.dir, "config.toml")
        path.write_text(text, encoding="utf-8")
        return config.load(path)

    def test_defaults(self):
        cfg = config.load(os.path.join(self.dir, "missing.toml"))
        self.assertEqual((cfg.host, cfg.port, cfg.scan_interval_sec, cfg.backup_keep), ("127.0.0.1", 8787, 150, 7))
        self.assertEqual((cfg.db_path, cfg.backup_dir), (str(config.ROOT / "wtbr.sqlite"), str(config.ROOT)))

    def test_values(self):
        cfg = self.load("port = 1234\nunknown = 1\nlog_file = 'x.log'\nbackup_dir = 'copies'\ndb_path = '%s'" % self.path)
        self.assertEqual((cfg.port, cfg.log_file), (1234, str(config.ROOT / "x.log")))
        self.assertEqual((cfg.backup_dir, cfg.db_path), (str(config.ROOT / "copies"), self.path))

    def test_unknown_keys_are_reported(self):
        warnings = self.load("port = 1234\nscan_intervall_sec = 60\nzzz = 1\nwarnings = 'x'").warnings
        self.assertEqual(len(warnings), 3)
        self.assertIn("scan_intervall_sec is ignored, did you mean scan_interval_sec?", warnings[0])
        self.assertTrue(warnings[1].endswith("unknown key zzz is ignored"))
        self.assertEqual(self.load("port = 1234").warnings, [])

    def test_unusable_values(self):
        for text, message in (('port = "abc"', "port must be a whole number, not 'abc'"), ("port = 0", "from 1 to 65535"),
                              ("port = 70000", "from 1 to 65535"), ("scan_interval_sec = 0", "at least 1"),
                              ("scan_interval_sec = inf", "whole number"), ("backup_keep = true", "whole number"),
                              ("host = ['a']", "host must be text"),
                              ("open_browser = 1", "open_browser must be true or false"),
                              ('open_browser = "false"', "true or false")):
            with self.subTest(text), self.assertRaisesRegex(config.ConfigError, message):
                self.load(text)
        cfg = self.load('port = "1234"\nmy_user_id = 42')       # the meaning is clear, so these are accepted
        self.assertEqual((cfg.port, cfg.my_user_id), (1234, "42"))

    def test_browser_opens_by_default_only_in_the_exe(self):
        self.assertIs(self.load("").open_browser, False)
        with mock.patch.object(sys, "frozen", True, create=True):
            self.assertIs(self.load("").open_browser, True)
            self.assertIs(self.load("open_browser = false").open_browser, False)

    def test_copies_go_next_to_the_database(self):
        self.assertEqual(self.load("db_path = '%s'" % self.path).backup_dir, self.dir)

    def test_windows_path_in_double_quotes(self):
        for text in (r'db_path = "C:\Users\me\wtbr.sqlite"', r'db_path = "D:\temp\wtbr.sqlite"'):
            with self.subTest(text), self.assertRaisesRegex(config.ConfigError, "single quotes"):
                self.load(text)
        # on Linux this is a relative path, so the project folder comes first
        self.assertTrue(self.load(r"db_path = 'D:\temp\wtbr.sqlite'").db_path.endswith(r"D:\temp\wtbr.sqlite"))

    def test_example_has_the_defaults_and_paths_in_single_quotes(self):
        example = config.ROOT / "config.example.toml"
        self.assertEqual(config.load(example), config.load(os.path.join(self.dir, "missing.toml")))
        for key in ("replays_dir", "db_path", "log_file", "backup_dir"):
            self.assertRegex(example.read_text(encoding="utf-8"), r"(?m)^(# )?%s = '" % key)

    def test_exe_keeps_its_files_next_to_itself(self):
        with mock.patch.object(sys, "frozen", True, create=True), \
                mock.patch.object(sys, "executable", os.path.join(self.dir, "wtbr.exe")):
            self.assertEqual(config._root(), Path(self.dir).resolve())


class ExeTest(DbTestCase):
    def run_exe(self, own_console, **main):
        with mock.patch.object(wtbr_exe, "main", **main), mock.patch("builtins.input") as wait, \
                mock.patch.object(wtbr_exe, "own_console", return_value=own_console), \
                contextlib.redirect_stderr(io.StringIO()) as err:
            return wtbr_exe.run(), wait.called, err.getvalue()

    def test_window_stays_open_after_an_error(self):
        self.assertEqual(self.run_exe(True, return_value=1), (1, True, ""))
        code, waited, err = self.run_exe(True, side_effect=ValueError("bad config"))
        self.assertEqual((code, waited), (1, True))
        self.assertIn("bad config", err)

    def test_no_waiting_in_a_terminal_or_without_an_error(self):
        self.assertEqual(self.run_exe(False, return_value=1), (1, False, ""))
        self.assertEqual(self.run_exe(True, return_value=None), (None, False, ""))


class CommandTest(DbTestCase):
    def run_app(self, *args, config=""):
        path = Path(self.dir, "config.toml")
        path.write_text("db_path = '%s'\nlog_file = '%s'\nreplays_dir = '%s'\n%s"
                        % (self.path, os.path.join(self.dir, "t.log"), self.dir, config), encoding="utf-8")
        out, root = io.StringIO(), logging.getLogger()
        # no network, and the handlers of the test run stay as they are
        with mock.patch("wtbr.unitnames.fetch", return_value={"tank_a": "Tank A"}), \
                mock.patch("wtbr.unitnames.fetch_maps", return_value={"avg_greece": "Attica"}), \
                mock.patch.object(root, "handlers", []), contextlib.redirect_stdout(out):
            try:
                return app.main([*args, "--config", str(path)]), out.getvalue().strip()
            finally:
                for h in root.handlers:
                    h.close()

    def test_scan_and_rescan(self):
        fake.write(self.dir)
        self.assertEqual(self.run_app("scan"), (None, "new battles: 1"))
        self.assertEqual(self.sql("SELECT name FROM unit_names"), [("Tank A",)])
        self.assertEqual(self.sql("SELECT * FROM map_names"), [("avg_greece", "Attica")])
        self.sql("UPDATE files SET status = 'error'")
        self.assertEqual(self.run_app("scan"), (None, "new battles: 0"))
        self.assertEqual(self.run_app("rescan"), (None, "new battles: 1"))

    def test_run_opens_the_browser_only_if_asked(self):
        for value, calls in (("true", [mock.call("http://localhost:1234/")]), ("false", [])):
            opened = threading.Event()
            httpd = mock.Mock(server_address=("127.0.0.1", 1234))
            # serve_forever returns at once here, so wait for the browser thread first
            httpd.serve_forever.side_effect = lambda: opened.wait(5 if calls else 0.2)
            with self.subTest(value), mock.patch("wtbr.server.create", return_value=httpd), \
                    mock.patch("wtbr.scanner.Scanner.run_forever"), \
                    mock.patch("webbrowser.open", side_effect=lambda url: opened.set() or True) as browser:
                self.assertEqual(self.run_app("run", config="open_browser = %s\n" % value), (None, ""))
                self.assertEqual(browser.mock_calls, calls)

    def test_looks_for_releases_unless_turned_off(self):
        for config, version, used in (("", "1.0.0", True), ("check_updates = false\n", "1.0.0", False),
                                      ("check_updates = true\n", "1.0.0", True), ("check_updates = true\n", "dev", True)):
            httpd = mock.Mock(server_address=("127.0.0.1", 1234))
            with self.subTest(config, version=version), mock.patch("wtbr.server.create", return_value=httpd) as create, \
                    mock.patch("wtbr.version.current", return_value=version), \
                    mock.patch("wtbr.scanner.Scanner.run_forever"):
                self.assertEqual(self.run_app("run", config=config), (None, ""))
                scanner, releases = create.call_args[0][1], create.call_args[0][-1]
                self.assertIs(scanner.releases, releases)
                self.assertEqual(releases is not None, used)

    def test_no_browser_is_not_an_error(self):
        for result in ({"return_value": False}, {"side_effect": OSError("no browser")}):
            with self.subTest(result), mock.patch("webbrowser.open", **result), self.assertLogs(level="WARNING") as logs:
                logging.disable(logging.NOTSET)
                self.addCleanup(logging.disable, logging.CRITICAL)
                app.open_dashboard("http://localhost:1234/")
            self.assertIn("cannot open the browser", logs.output[0])

    def test_unknown_key_is_logged(self):
        logging.disable(logging.NOTSET)
        self.addCleanup(logging.disable, logging.CRITICAL)
        with contextlib.redirect_stderr(io.StringIO()):
            self.run_app("scan", config="prot = 1\n")
        self.assertIn("did you mean port?", Path(self.dir, "t.log").read_text(encoding="utf-8"))

    def test_unusable_config(self):
        path = Path(self.dir, "bad.toml")
        path.write_text(r'db_path = "C:\Users\me\wtbr.sqlite"')
        with contextlib.redirect_stderr(io.StringIO()) as err:
            self.assertEqual(app.main(["scan", "--config", str(path)]), 1)
        self.assertIn("single quotes", err.getvalue())

    def test_unusable_database(self):
        Path(self.path).write_text("this is not a database" * 100)
        self.assertEqual(self.run_app("scan"), (1, ""))


class LogFileTest(DbTestCase):
    def setUp(self):
        super().setUp()
        self.log = os.path.join(self.dir, "t.log")
        self.handler = app.LogFile(self.log)
        self.handler.maxBytes = 1000
        self.addCleanup(self.handler.close)

    def write(self, numbers):
        for n in numbers:
            self.handler.emit(logging.makeLogRecord({"msg": "line %04d" % n}))

    def test_rotation(self):
        self.write(range(150))
        self.assertEqual(self.files(".log"), ["t.log", "t.old.log"])
        lines = (Path(self.dir, "t.old.log").read_text() + Path(self.log).read_text()).split("\n")[:-1]
        self.assertEqual(lines, ["line %04d" % n for n in range(150 - len(lines), 150)])

    def test_nothing_is_lost_while_another_copy_has_the_log_open(self):
        with mock.patch("os.replace", side_effect=PermissionError):
            self.write(range(300))
        self.assertEqual(len(Path(self.log).read_text().splitlines()), 300)


class LocaleTest(DbTestCase):
    def test_translations_match_english(self):
        english = i18n._read("en")
        placeholders = lambda v: set(re.findall(r"\{(\w+)\}", " ".join(v.values()) if isinstance(v, dict) else v))
        self.assertIn("uk", i18n.available())
        for code in i18n.available():
            strings = i18n._read(code)
            with self.subTest(code):
                self.assertEqual(strings.keys(), english.keys())
                for key, value in strings.items():
                    self.assertTrue(i18n._valid(value, english[key]), key)
                    self.assertEqual(placeholders(value), placeholders(english[key]), key)

    def test_page_uses_existing_texts(self):
        used = set(re.findall(r'data-i18n(?:-label)?="(\w+)"', PAGE)) | set(re.findall(r'\btr?\("(\w+)"', PAGE))
        self.assertGreater(len(used), 40)
        self.assertEqual(used - i18n._read("en").keys(), set())

    def test_problems_fall_back_to_english(self):
        with mock.patch.object(i18n, "LOCALES_DIR", Path(self.dir)):
            Path(self.dir, "en.json").write_text('{"a": "A", "b": "B"}')
            Path(self.dir, "de.json").write_text('{"a": "Ä", "b": 5, "c": "C"}', encoding="utf-8")
            Path(self.dir, "fr.json").write_text("{broken")
            Path(self.dir, "ru.json").write_text('{"a": "R"}')
            self.assertEqual(i18n.load("de"), ("de", {"a": "Ä", "b": "B"}))
            for code in ("fr", "ru", "xx", "../en"):
                self.assertEqual(i18n.load(code), ("en", {"a": "A", "b": "B"}), code)
            self.assertEqual(i18n.available(), ["de", "en", "fr"])
