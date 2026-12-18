"""Periodic scan of the replays folder."""
import logging
import os
import threading
import time
from datetime import datetime

from . import replay

log = logging.getLogger(__name__)
GIVE_UP_AFTER_SEC = 6 * 3600   # a replay without results this old is not going to get them


class Scanner:
    def __init__(self, db, replays_dir, my_user_id=None, interval=150):
        self.db = db
        self.replays_dir = replays_dir
        self.my_user_id = my_user_id
        self.interval = interval
        self._lock = threading.Lock()

    def scan_once(self):
        with self._lock:
            added = 0
            try:
                entries = list(e for e in os.scandir(self.replays_dir)
                                 if e.is_file() and e.name.lower().endswith(".wrpl"))
            except FileNotFoundError:
                log.error("replays folder not found: %s", self.replays_dir)
                return 0
            entries.sort(key=lambda e: (e.stat().st_mtime, e.name))
            for e in entries:
                st = e.stat()
                known = self.db.file_state(e.name)
                if known and known["status"] != "pending" and known["size"] == st.st_size \
                        and abs(known["mtime"] - st.st_mtime) < 1:
                    continue
                if time.time() - st.st_mtime < 20:      # still being written
                    continue
                try:
                    b = replay.read(e.path, self.my_user_id)
                except replay.NotReady as ex:
                    status = "skipped" if time.time() - st.st_mtime > GIVE_UP_AFTER_SEC else "pending"
                    self.db.mark_file(e.name, st.st_size, st.st_mtime, status, str(ex))
                    continue
                except replay.Unsupported as ex:
                    self.db.mark_file(e.name, st.st_size, st.st_mtime, "skipped", str(ex))
                    continue
                except OSError as ex:                   # locked or gone for now, the next scan tries again
                    log.warning("cannot open %s: %s", e.name, ex)
                    self.db.mark_file(e.name, st.st_size, st.st_mtime, "pending", str(ex))
                    continue
                except Exception as ex:
                    log.exception("failed to read %s", e.name)
                    self.db.mark_file(e.name, st.st_size, st.st_mtime, "error", repr(ex))
                    continue
                self.db.save_battle(b)
                self.db.mark_file(e.name, st.st_size, st.st_mtime, "ok")
                added += 1
                log.info("%s: %s %s, my BR %.1f, battle BR %.1f (%s)", e.name, b["country"], b["mode"],
                         b["my_br"], b["battle_br"], b["delta"])
            self.db.set_meta("last_scan", datetime.now().isoformat(sep=" ", timespec="seconds"))
            return added

    def run_forever(self):
        while True:
            try:
                self.scan_once()
            except Exception:
                log.exception("scan failed")
            time.sleep(self.interval)
