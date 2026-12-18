"""Entry point: python -m wtbr [run|scan|rescan|names] [--config path]"""
import argparse
import logging
import sqlite3
import sys
import threading

from . import config, db as dbmod, scanner as scanmod, server, unitnames


def main(argv=None):
    ap = argparse.ArgumentParser(prog="wtbr", description="War Thunder BR statistics from replays")
    ap.add_argument("command", nargs="?", default="run", choices=["run", "scan", "rescan", "names"],
                    help="run: scanner + dashboard (default); scan: process new replays once; "
                         "rescan: the same, but also retry skipped and failed replays; "
                         "names: refresh vehicle names")
    ap.add_argument("--config", help="path to config.toml")
    ap.add_argument("-v", "--verbose", action="store_true")
    args = ap.parse_args(argv)

    cfg = config.load(args.config)
    handlers = [logging.FileHandler(cfg.log_file, encoding="utf-8")]
    if sys.stderr:
        handlers.append(logging.StreamHandler())
    logging.basicConfig(level=logging.DEBUG if args.verbose else logging.INFO, handlers=handlers,
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s")

    try:
        db = dbmod.Database(cfg.db_path)
    except (dbmod.SchemaError, sqlite3.Error) as e:
        logging.error("cannot open or upgrade the database %s: %s", cfg.db_path, e)
        return 1
    sc = scanmod.Scanner(db, cfg.replays_dir, cfg.my_user_id or None, cfg.scan_interval_sec)

    if args.command == "names":
        unitnames.refresh(db, cfg.names_language)
        return
    if args.command in ("scan", "rescan"):
        if not db.unit_names():
            unitnames.refresh(db, cfg.names_language)
        print("new battles:", sc.scan_once(retry_failed=args.command == "rescan"))
        return

    try:
        httpd = server.create(db, sc, cfg.host, cfg.port, cfg.language)
    except OSError as e:
        logging.error("cannot open %s:%d, is another copy of the app already running? Stop it first. (%s)",
                      cfg.host, cfg.port, e)
        return 1

    logging.info("replays: %s, every %ds, db: %s", cfg.replays_dir, cfg.scan_interval_sec, cfg.db_path)
    if not db.unit_names():
        threading.Thread(target=unitnames.refresh, args=(db, cfg.names_language), daemon=True).start()
    threading.Thread(target=sc.run_forever, daemon=True, name="scanner").start()
    try:
        server.serve(httpd)
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    sys.exit(main())
