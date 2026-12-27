"""Periodic scan of the replays folder."""
import json
import logging
import os
import re
import sqlite3
import threading
import time
from datetime import datetime

from . import replay, unitnames

log = logging.getLogger(__name__)
GIVE_UP_AFTER_SEC = 6 * 3600   # a replay without results this old is not going to get them
# Pauses between downloads of vehicle names: the datamine may not have a new vehicle yet, or never get it
NAMES_PAUSE_SEC = 24 * 3600
NAMES_RETRY_SEC = 3600          # after a failed download
# The game keeps the last 100 replays it saved itself and deletes the oldest first. Renamed ones are not counted.
AUTOSAVE = re.compile(r"#(\d{4})\.(\d\d)\.(\d\d) (\d\d)\.(\d\d)\.\d\d\.wrpl")
AUTOSAVES_FULL = 90             # a little less than 100: the user may have deleted or renamed a few since


class Scanner:
    def __init__(self, db, replays_dir, my_user_id=None, interval=150, backup_dir=None, backup_keep=0,
                 names_language=None, releases=None):
        self.db = db
        self.replays_dir = replays_dir
        self.my_user_id = my_user_id
        self.interval = interval
        self.backup_dir = backup_dir
        self.backup_keep = backup_keep
        self.names_language = names_language    # None = never download vehicle and map names
        self.releases = releases                # None = never look for new releases
        self._names_failed = {}                 # kind of names -> time of the last failed download
        self._no_details = set()                # replays that can no longer be read, not tried again until a restart
        self._new_formats = set()               # already reported
        self._lock = threading.Lock()

    def scan_once(self, retry_failed=False):
        """Read new and changed replays; with retry_failed also the ones marked as skipped or error."""
        again = ("pending", "skipped", "error") if retry_failed else ("pending",)
        with self._lock:
            added = 0
            try:
                entries = list(e for e in os.scandir(self.replays_dir)
                                 if e.is_file() and e.name.lower().endswith(".wrpl"))
            except OSError as ex:
                log.error("cannot open the replays folder %s: %s", self.replays_dir, ex)
                self.db.set_meta("folder_problem", self.replays_dir)
                return 0
            self.db.set_meta("folder_problem", "")
            entries.sort(key=lambda e: (e.stat().st_mtime, e.name))
            self._check_missed(entries)
            for e in entries:
                st = e.stat()
                known = self.db.file_state(e.name)
                if known and known["status"] not in again and known["size"] == st.st_size \
                        and abs(known["mtime"] - st.st_mtime) < 1:
                    continue
                if time.time() - st.st_mtime < 20:      # still being written
                    continue
                try:
                    b = replay.read(e.path, self.my_user_id)
                except replay.NotReady as ex:
                    status = "skipped" if time.time() - st.st_mtime > GIVE_UP_AFTER_SEC else "pending"
                    self.db.mark_file(e.name, st.st_size, st.st_mtime, status, str(ex))
                    log.log(logging.INFO if retry_failed else logging.DEBUG, "%s %s: %s", status, e.name, ex)
                    continue
                except replay.Unsupported as ex:
                    self.db.mark_file(e.name, st.st_size, st.st_mtime, "skipped", str(ex))
                    log.log(logging.INFO if retry_failed else logging.DEBUG, "skipped %s: %s", e.name, ex)
                    continue
                except OSError as ex:                   # locked or gone for now, the next scan tries again
                    log.warning("cannot open %s: %s", e.name, ex)
                    self.db.mark_file(e.name, st.st_size, st.st_mtime, "pending", str(ex))
                    continue
                except Exception as ex:
                    log.exception("failed to read %s", e.name)
                    self.db.mark_file(e.name, st.st_size, st.st_mtime, "error", repr(ex))
                    continue
                self._check_format(b)
                old_name = self.db.save_battle(b)
                self.db.mark_file(e.name, st.st_size, st.st_mtime, "ok")
                if old_name:
                    log.info("%s: the same battle as %s, not counted again", e.name, old_name)
                    continue
                added += 1
                log.info("%s: %s %s, my BR %.1f, battle BR %.1f (%s)", e.name, b["country"], b["mode"],
                         b["my_br"], b["battle_br"], b["delta"])
            self._fill_headers(entries)
            self._fill_details(entries)
            # only files that still exist: nothing can be done about the deleted ones
            errors = self.db.error_files()
            self.db.set_meta("error_files", str(sum(e.name in errors for e in entries)))
            self.db.set_meta("last_scan", datetime.now().isoformat(sep=" ", timespec="seconds"))
            self._backup()
            return added

    def update_names(self):
        """Download vehicle names if the user's setups have a vehicle without one, and map names if a battle has such a map."""
        if self.names_language:
            self._update_names("vehicles", self.db.unnamed_units(), self.db.unit_names(), "names_updated", unitnames.refresh)
            self._update_names("maps", self.db.unnamed_maps(), self.db.map_names(), "map_names_updated", unitnames.refresh_maps)

    def _update_names(self, kind, unnamed, known, meta_key, refresh):
        if not unnamed:
            return
        now, failed = time.time(), self._names_failed.get(kind)
        last = float(self.db.meta().get(meta_key) or 0)
        # "0 <=": a clock that was set back does not block the download
        if known and 0 <= now - last < NAMES_PAUSE_SEC:
            return
        if failed is not None and 0 <= now - failed < NAMES_RETRY_SEC:
            return
        log.info("%s without a name: %s", kind, ", ".join(sorted(unnamed)))
        self._names_failed[kind] = None if refresh(self.db, self.names_language) else now

    def _backup(self):
        if self.backup_keep < 1:
            return
        try:
            self.db.daily_backup(self.backup_dir, self.backup_keep)
        except (OSError, sqlite3.Error) as ex:          # the next scan tries again
            log.error("database backup to %s failed: %s", self.backup_dir, ex)

    def _fill_headers(self, entries):
        """Battles saved before the session type and start time were stored: take them from the replays that still exist."""
        missing = self.db.files_without_header()
        for e in entries:
            if e.name in missing:
                try:
                    head = replay.header(e.path)
                except OSError as ex:                   # locked or gone for now, the next scan tries again
                    log.warning("cannot open %s: %s", e.name, ex)
                    continue
                if head is not None:
                    session_type, start = head
                    old_name = self.db.set_header(e.name, session_type, start, replay.local_time(start) if start else None)
                    if old_name:
                        log.info("%s: the same battle as %s, counted once now", e.name, old_name)

    def _fill_details(self, entries):
        """The same for the numbers inside the results, this needs the whole replay."""
        missing = self.db.files_without_details()
        filled = 0
        for e in entries:
            if e.name not in missing or e.name in self._no_details:
                continue
            try:
                self.db.set_details(replay.read(e.path, missing[e.name]))
                filled += 1
            except OSError as ex:                       # locked or gone for now, the next scan tries again
                log.warning("cannot open %s: %s", e.name, ex)
            except sqlite3.Error:
                raise
            except Exception as ex:
                log.warning("no details of the saved battle %s: %r", e.name, ex)
                self._no_details.add(e.name)
        if filled:
            log.info("details added to saved battles: %d", filled)

    def _check_missed(self, entries):
        """Remember the period from which the game may have deleted replays before they were read.

        One known replay in the folder is enough to rule it out: all the deleted ones are older than that one.
        """
        names = sorted(e.name for e in entries if AUTOSAVE.fullmatch(e.name))
        known = self.db.file_names()
        if len(names) < AUTOSAVES_FULL or not known.isdisjoint(names):
            return
        last = max(filter(AUTOSAVE.fullmatch, known), default=None)     # the names sort by time
        if last is None or last > names[0]:     # a new database, or the folder of another computer
            return
        start, end = ("%s-%s-%s %s:%s" % AUTOSAVE.fullmatch(n).groups() for n in (last, names[0]))
        self.db.set_meta("missed_battles", json.dumps({"from": start, "to": end}))
        log.warning("battles between %s and %s may be missing: the game keeps only the last 100 replays", start, end)

    def _check_format(self, b):
        n = b["replay_format"]
        if n not in replay.KNOWN_FORMATS and n not in self._new_formats:
            self._new_formats.add(n)
            log.warning("%s has a new replay format version %d, this app was checked with the game version %s: "
                        "the numbers may be wrong", b["file"], n, replay.TESTED_GAME)

    def run_forever(self):
        while True:
            try:
                self.scan_once()
                self.update_names()
            except Exception:
                log.exception("scan failed")
            if self.releases:       # also after a failed scan: a new release may have the fix
                try:
                    self.releases.update()
                except Exception:
                    log.exception("release check failed")
            time.sleep(self.interval)
