"""Entry point: python -m wtbr [run|scan|rescan|names] [--config path]"""
import argparse
import logging
import logging.handlers
import os
import sqlite3
import sys
import threading
import webbrowser
from pathlib import Path

from . import config, db as dbmod, releases, replay, scanner as scanmod, server, unitnames, version


class LogFile(logging.handlers.RotatingFileHandler):
    """At 1 MB the log becomes <name>.old.log and a new one is started."""

    def __init__(self, path):
        super().__init__(path, maxBytes=1_000_000, backupCount=1, encoding="utf-8")

    def doRollover(self):
        if self.stream:
            self.stream.close()
        p = Path(self.baseFilename)
        try:
            os.replace(p, p.with_name("%s.old%s" % (p.stem, p.suffix)))
        except OSError:         # Windows: another copy of the app has the log open, keep writing to the same file
            pass
        self.stream = self._open()


def open_dashboard(url):
    """Open the dashboard in the default browser. The app works without it, so a failure is only logged."""
    try:
        opened = webbrowser.open(url)
    except Exception as e:
        logging.warning("cannot open the browser: %s", e)
        return
    if not opened:
        logging.warning("cannot open the browser, open %s yourself", url)


def main(argv=None):
    ap = argparse.ArgumentParser(prog="wtbr", description="War Thunder BR statistics from replays")
    ap.add_argument("command", nargs="?", default="run", choices=["run", "scan", "rescan", "names"],
                    help="run: scanner + dashboard (default); scan: process new replays once; "
                         "rescan: the same, but also retry skipped and failed replays; "
                         "names: refresh vehicle and map names")
    ap.add_argument("--config", help="path to config.toml")
    ap.add_argument("-v", "--verbose", action="store_true")
    args = ap.parse_args(argv)

    try:
        cfg = config.load(args.config)
    except config.ConfigError as e:     # the log file is not known yet
        print("cannot read the config", e, file=sys.stderr)
        return 1
    handlers = [LogFile(cfg.log_file)]
    if sys.stderr:
        handlers.append(logging.StreamHandler())
    logging.basicConfig(level=logging.DEBUG if args.verbose else logging.INFO, handlers=handlers,
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    for text in cfg.warnings:
        logging.warning(text)

    try:
        db = dbmod.Database(cfg.db_path)
    except (dbmod.SchemaError, sqlite3.Error) as e:
        logging.error("cannot open or upgrade the database %s: %s", cfg.db_path, e)
        return 1
    sc = scanmod.Scanner(db, cfg.replays_dir, cfg.my_user_id or None, cfg.scan_interval_sec,
                         cfg.backup_dir, cfg.backup_keep, cfg.names_language)

    if args.command == "names":
        unitnames.refresh(db, cfg.names_language)
        unitnames.refresh_maps(db, cfg.names_language)
        return
    if args.command in ("scan", "rescan"):
        print("new battles:", sc.scan_once(retry_failed=args.command == "rescan"))
        sc.update_names()
        return

    app_version = version.current()
    if cfg.check_updates:
        sc.releases = releases.ReleaseCheck(db, app_version)
        if not releases.number(app_version):
            logging.info("new releases are not looked for: the version of the app is unknown")
    try:
        httpd = server.create(db, sc, cfg.host, cfg.port, cfg.language, app_version, sc.releases)
    except OSError as e:
        logging.error("cannot open %s:%d, is another copy of the app already running? Stop it first. (%s)",
                      cfg.host, cfg.port, e)
        return 1

    logging.info("version: %s, replays checked with the game version %s", app_version, replay.TESTED_GAME)
    logging.info("replays: %s, every %ds, db: %s", cfg.replays_dir, cfg.scan_interval_sec, cfg.db_path)
    threading.Thread(target=sc.run_forever, daemon=True, name="scanner").start()
    if cfg.open_browser:        # the port is already open, so the page waits until serve() answers
        threading.Thread(target=open_dashboard, args=(server.url(httpd),), daemon=True, name="browser").start()
    try:
        server.serve(httpd)
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    sys.exit(main())
