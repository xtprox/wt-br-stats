"""SQLite storage."""
import hashlib
import json
import logging
import os
import re
import sqlite3
import threading
import zlib
from contextlib import closing, contextmanager
from datetime import datetime
from pathlib import Path

from . import unitnames

log = logging.getLogger(__name__)

# Version 0 of the structure. Do not edit it: every change goes to MIGRATIONS, for new databases too.
SCHEMA = """
CREATE TABLE IF NOT EXISTS files (
    name TEXT PRIMARY KEY,
    size INTEGER NOT NULL,
    mtime REAL NOT NULL,
    status TEXT NOT NULL,          -- ok | pending | skipped | error
    message TEXT,
    processed_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS setups (
    key TEXT PRIMARY KEY,
    country TEXT NOT NULL,
    mode TEXT NOT NULL,
    br REAL NOT NULL,
    units TEXT NOT NULL,           -- JSON list of {unit, type, br, rank}
    alias TEXT
);
CREATE TABLE IF NOT EXISTS battles (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    file TEXT UNIQUE NOT NULL,
    started_at TEXT NOT NULL,
    level TEXT, mission TEXT, mode TEXT, result TEXT, time_played INTEGER,
    my_user_id TEXT, country TEXT, setup_key TEXT REFERENCES setups(key),
    my_br REAL NOT NULL, battle_br REAL NOT NULL, battle_min_br REAL NOT NULL,
    delta_steps INTEGER NOT NULL, delta TEXT NOT NULL,
    players_count INTEGER, players_above INTEGER, players_top INTEGER,
    my_kills INTEGER, my_deaths INTEGER, my_score INTEGER
);
CREATE INDEX IF NOT EXISTS battles_started ON battles(started_at);
CREATE TABLE IF NOT EXISTS players (
    battle_id INTEGER NOT NULL REFERENCES battles(id) ON DELETE CASCADE,
    user_id TEXT, name TEXT, clan TEXT, team INTEGER, country TEXT,
    br REAL, units TEXT, kills INTEGER, deaths INTEGER, score INTEGER
);
CREATE TABLE IF NOT EXISTS unit_names (unit TEXT PRIMARY KEY, name TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT);
"""

# Entry N (a tuple of SQL statements) upgrades the structure from version N to N + 1. The version is kept in
# PRAGMA user_version. Only append: users' databases have already gone through the released entries.
MIGRATIONS = [
    ("ALTER TABLE battles ADD COLUMN session_type INTEGER",),   # NULL = unknown
    # Nicknames, clans and account IDs of players are not kept; is_me marks the row of the user.
    ("CREATE TABLE players_new (battle_id INTEGER NOT NULL REFERENCES battles(id) ON DELETE CASCADE, "
     "is_me INTEGER NOT NULL, team INTEGER, country TEXT, br REAL, units TEXT, kills INTEGER, deaths INTEGER, score INTEGER)",
     "INSERT INTO players_new SELECT p.battle_id, COALESCE(p.user_id = b.my_user_id, 0), p.team, p.country, p.br, "
     "p.units, p.kills, p.deaths, p.score FROM players p JOIN battles b ON b.id = p.battle_id",
     "DROP TABLE players",
     "ALTER TABLE players_new RENAME TO players"),
    # started_at used to hold the time from the file name, which is the end of the battle. The scanner then fills
    # start_time (unix, NULL = unknown) and the exact started_at from the replays that still exist.
    ("ALTER TABLE battles ADD COLUMN start_time INTEGER",
     "UPDATE battles SET started_at = COALESCE(datetime(started_at, '-' || COALESCE(time_played, 0) || ' seconds'), started_at)"),
    # The scanner fills these from the replays that still exist, NULL = unknown.
    # premade: the player is in a squad made by invitation, not by the matchmaker.
    ("ALTER TABLE battles ADD COLUMN replay_format INTEGER",
     "ALTER TABLE battles ADD COLUMN my_assists INTEGER",
     "ALTER TABLE battles ADD COLUMN my_captures INTEGER",
     "ALTER TABLE battles ADD COLUMN my_missile_evades INTEGER",
     "ALTER TABLE battles ADD COLUMN my_shell_intercepts INTEGER",
     "ALTER TABLE players ADD COLUMN premade INTEGER"),
    ("CREATE TABLE map_names (level TEXT PRIMARY KEY, name TEXT NOT NULL)",),
]


# filled later for the battles saved before these columns existed
DETAILS = ["replay_format", "my_assists", "my_captures", "my_missile_evades", "my_shell_intercepts"]

TEAM_NUMBERS = ("team_size", "my_place", "top_mine", "top_enemy", "premade_mine", "premade_enemy")


class SchemaError(Exception):
    """The database structure does not fit this version of the app."""


def setup_key(country, mode, units):
    ids = sorted(u["unit"] for u in units)
    return hashlib.sha1(json.dumps([country, mode, ids]).encode()).hexdigest()[:12]


class Database:
    def __init__(self, path):
        self.path = path
        self._lock = threading.Lock()
        self._migrate()

    def _migrate(self):
        """Bring the structure up to date: all missing migrations in one transaction, after a backup."""
        with closing(sqlite3.connect(self.path, timeout=30, isolation_level=None)) as c:
            # foreign keys stay off (the default): rebuilding a table would otherwise delete the rows that refer to it
            target = len(MIGRATIONS)
            version = c.execute("PRAGMA user_version").fetchone()[0]
            if version == target:
                return
            is_new = not c.execute("SELECT 1 FROM sqlite_master LIMIT 1").fetchone()
            c.execute("PRAGMA secure_delete = ON")     # what a migration removes must not stay readable in the file
            if version == 0:
                c.executescript(SCHEMA)
            c.execute("BEGIN IMMEDIATE")
            try:
                version = c.execute("PRAGMA user_version").fetchone()[0]    # another copy may have been faster
                if version > target:
                    raise SchemaError("the database has structure version %d, this app only knows %d: "
                                      "update the app" % (version, target))
                if version < target and not is_new:
                    self._backup()
                for statements in MIGRATIONS[version:]:
                    for sql in statements:
                        c.execute(sql)
                c.execute("PRAGMA user_version = %d" % target)
                c.execute("COMMIT")
            except BaseException:
                if c.in_transaction:
                    c.execute("ROLLBACK")
                raise
            if version < target and not is_new:
                log.info("database structure upgraded from version %d to %d", version, target)

    def _backup(self):
        p = Path(self.path)
        target = p.with_name("%s.backup-%s%s" % (p.stem, datetime.now().strftime("%Y%m%d-%H%M%S"), p.suffix))
        self._copy_to(target)
        log.info("database backup before the upgrade: %s", target)

    def _copy_to(self, target):
        with closing(sqlite3.connect(self.path, timeout=30)) as src, closing(sqlite3.connect(target)) as dst:
            src.backup(dst)
            return dst.execute("PRAGMA quick_check").fetchone()[0]

    def daily_backup(self, folder, keep):
        """At most one copy a day, only if there are new battles since the last one; the newest `keep` copies stay."""
        p, folder = Path(self.path), Path(folder)
        ours = re.compile(re.escape(p.stem) + r"\.daily-\d{8}" + re.escape(p.suffix))
        target = folder / ("%s.daily-%s%s" % (p.stem, datetime.now().strftime("%Y%m%d"), p.suffix))
        with self.connect() as c:
            last_battle = str(c.execute("SELECT COALESCE(MAX(id), 0) FROM battles").fetchone()[0])
        if last_battle == "0" or target.exists():
            return None
        folder.mkdir(parents=True, exist_ok=True)
        copies = [f for f in folder.iterdir() if ours.fullmatch(f.name)]
        if copies and self.meta().get("backup_last_battle") == last_battle:
            return None
        # under a temporary name first, so that an interrupted copy never looks like a good one
        tmp = folder / ("%s.%d.tmp" % (target.name, os.getpid()))
        try:
            check = self._copy_to(tmp)
            if check != "ok":       # keep the older copies, they may be the only good ones
                raise sqlite3.DatabaseError("the database is damaged: %s" % check)
            os.replace(tmp, target)
        finally:
            tmp.unlink(missing_ok=True)
        self.set_meta("backup_last_battle", last_battle)
        log.info("daily database backup: %s", target)
        for old in sorted(copies, key=lambda f: f.name)[:max(0, len(copies) + 1 - keep)]:
            old.unlink()
        return target

    @contextmanager
    def connect(self):
        """One transaction: committed at the end, rolled back on an error. The connection is always closed."""
        with closing(sqlite3.connect(self.path, timeout=30)) as c:
            c.row_factory = sqlite3.Row
            c.execute("PRAGMA foreign_keys = ON")
            with c:
                yield c

    # --- files -------------------------------------------------------------
    def file_state(self, name):
        with self.connect() as c:
            r = c.execute("SELECT * FROM files WHERE name = ?", (name,)).fetchone()
            return dict(r) if r else None

    def mark_file(self, name, size, mtime, status, message=None):
        now = datetime.now().isoformat(sep=" ", timespec="seconds")
        with self._lock, self.connect() as c:
            c.execute("INSERT INTO files(name, size, mtime, status, message, processed_at) VALUES (?,?,?,?,?,?) "
                      "ON CONFLICT(name) DO UPDATE SET size=excluded.size, mtime=excluded.mtime, "
                      "status=excluded.status, message=excluded.message, processed_at=excluded.processed_at",
                      (name, size, mtime, status, message, now))
            if status == "ok":
                row = c.execute("SELECT value FROM meta WHERE key = 'last_file_mtime'").fetchone()
                if row is None or float(row[0]) <= mtime:
                    c.executemany("INSERT INTO meta(key, value) VALUES (?, ?) "
                                  "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                                  [("last_file", name), ("last_file_mtime", str(mtime))])

    def file_names(self):
        with self.connect() as c:
            return {r["name"] for r in c.execute("SELECT name FROM files")}

    def error_files(self):
        with self.connect() as c:
            return {r["name"] for r in c.execute("SELECT name FROM files WHERE status = 'error'")}

    def set_meta(self, key, value):
        with self._lock, self.connect() as c:
            c.execute("INSERT INTO meta(key, value) VALUES (?, ?) "
                      "ON CONFLICT(key) DO UPDATE SET value = excluded.value", (key, value))

    def meta(self):
        with self.connect() as c:
            return {r["key"]: r["value"] for r in c.execute("SELECT key, value FROM meta")}

    def version(self):
        """Changes whenever a battle is saved (ids are never reused), gets its start time or details, vehicle or map names
        are first loaded or a setup is renamed."""
        with self.connect() as c:
            aliases = [tuple(r) for r in c.execute("SELECT key, alias FROM setups WHERE alias IS NOT NULL ORDER BY key")]
            return "%d-%d-%d-%d-%d-%08x" % (*c.execute("SELECT (SELECT COALESCE(MAX(id), 0) FROM battles), "
                                                "(SELECT COUNT(start_time) FROM battles), (SELECT COUNT(replay_format) FROM battles), "
                                                "(SELECT COUNT(*) FROM unit_names), (SELECT COUNT(*) FROM map_names)").fetchone(), zlib.crc32(repr(aliases).encode()))

    # --- battles -----------------------------------------------------------
    @staticmethod
    def _delete_copies(c, file, start_time, my_user_id):
        """Delete the same battle saved from a replay with another name and return that name.

        Nobody starts two battles in the same second, so the start time tells that it is the same one.
        """
        same = "start_time = ? AND my_user_id = ? AND file <> ?"     # never true for an unknown start time
        row = c.execute("SELECT file FROM battles WHERE " + same, (start_time, my_user_id, file)).fetchone()
        c.execute("DELETE FROM battles WHERE " + same, (start_time, my_user_id, file))
        return row["file"] if row else None

    @staticmethod
    def _save_players(c, battle_id, players):
        c.execute("DELETE FROM players WHERE battle_id = ?", (battle_id,))
        c.executemany("INSERT INTO players(battle_id, is_me, team, country, br, units, kills, deaths, score, premade) "
                      "VALUES (?,?,?,?,?,?,?,?,?,?)",
                      [(battle_id, p["is_me"], p["team"], p["country"], p["br"], json.dumps([u["unit"] for u in p["units"]]),
                        p["kills"], p["deaths"], p["score"], p["premade"]) for p in players])

    def save_battle(self, b):
        """Returns the old name of the replay if this battle was already saved under another one."""
        key = setup_key(b["country"], b["mode"], b["units"])
        with self._lock, self.connect() as c:
            # the BRs of a setup are the ones of its newest battle, also when an older replay is read later
            c.execute("INSERT INTO setups(key, country, mode, br, units) VALUES (?,?,?,?,?) "
                      "ON CONFLICT(key) DO UPDATE SET br=excluded.br, units=excluded.units "
                      "WHERE NOT EXISTS (SELECT 1 FROM battles WHERE setup_key = excluded.key AND started_at > ?)",
                      (key, b["country"], b["mode"], b["my_br"], json.dumps(b["units"]), b["started_at"]))
            c.execute("DELETE FROM battles WHERE file = ?", (b["file"],))
            old_name = self._delete_copies(c, b["file"], b["start_time"], b["my_user_id"])
            cols = ["file", "started_at", "level", "mission", "mode", "result", "time_played", "my_user_id",
                    "country", "my_br", "battle_br", "battle_min_br", "delta_steps", "delta", "players_count",
                    "players_above", "players_top", "my_kills", "my_deaths", "my_score", "session_type", "start_time", *DETAILS]
            cur = c.execute("INSERT INTO battles(%s, setup_key) VALUES (%s, ?)" % (",".join(cols), ",".join("?" * len(cols))),
                            [b[k] for k in cols] + [key])
            self._save_players(c, cur.lastrowid, b["players"])
        return old_name

    def files_without_header(self):
        with self.connect() as c:
            return {r["file"] for r in c.execute("SELECT file FROM battles WHERE session_type IS NULL OR start_time IS NULL")}

    def set_header(self, file, session_type, start_time, started_at):
        """Fill the fields that older versions did not store. An unknown start time keeps the estimated started_at."""
        with self._lock, self.connect() as c:
            c.execute("UPDATE battles SET session_type = ?, start_time = ?, started_at = COALESCE(?, started_at) "
                      "WHERE file = ?", (session_type, start_time, started_at, file))
            row = c.execute("SELECT my_user_id FROM battles WHERE file = ?", (file,)).fetchone()
            return self._delete_copies(c, file, start_time, row["my_user_id"]) if row else None

    def files_without_details(self):
        """{file: account ID} of the battles saved before DETAILS were stored."""
        with self.connect() as c:
            return {r["file"]: r["my_user_id"] for r in c.execute("SELECT file, my_user_id FROM battles WHERE replay_format IS NULL")}

    def set_details(self, b):
        """Fill DETAILS and the players of a saved battle, the rest of it stays."""
        with self._lock, self.connect() as c:
            row = c.execute("SELECT id FROM battles WHERE file = ?", (b["file"],)).fetchone()
            if row:
                c.execute("UPDATE battles SET %s WHERE id = ?" % ", ".join(k + " = ?" for k in DETAILS),
                          [b[k] for k in DETAILS] + [row["id"]])
                self._save_players(c, row["id"], b["players"])

    @staticmethod
    def _enemies(c):
        """{battle: {nation: players in the enemy team}}"""
        result = {}
        for r in c.execute("SELECT p.battle_id, p.country, COUNT(*) AS n FROM battles b "
                           "JOIN players me ON me.battle_id = b.id AND me.is_me "
                           "JOIN players p ON p.battle_id = b.id AND p.team <> me.team GROUP BY p.battle_id, p.country"):
            result.setdefault(r["battle_id"], {})[r["country"]] = r["n"]
        return result

    @staticmethod
    def _player_brs(c):
        """{battle: {BR: players}}, the highest BR first"""
        result = {}
        for r in c.execute("SELECT battle_id, br, COUNT(*) AS n FROM players WHERE br IS NOT NULL "
                           "GROUP BY battle_id, br ORDER BY br DESC"):
            result.setdefault(r["battle_id"], {})["%.1f" % r["br"]] = r["n"]
        return result

    @staticmethod
    def _br_kd(c):
        """{battle: {BR: [kills, deaths]}} without the user"""
        result = {}
        for r in c.execute("SELECT battle_id, br, SUM(kills) AS kills, SUM(deaths) AS deaths FROM players "
                           "WHERE br IS NOT NULL AND NOT is_me GROUP BY battle_id, br"):
            result.setdefault(r["battle_id"], {})["%.1f" % r["br"]] = [r["kills"], r["deaths"]]
        return result

    @staticmethod
    def _team_numbers(c):
        """{battle: TEAM_NUMBERS}"""
        rows = c.execute("SELECT b.id, SUM(p.team = me.team) AS team_size, "
                         "1 + SUM(p.team = me.team AND p.score > me.score) AS my_place, "
                         "SUM(p.team = me.team AND p.br = b.battle_br) AS top_mine, "
                         "SUM(p.team <> me.team AND p.br = b.battle_br) AS top_enemy, "
                         "CASE WHEN COUNT(p.premade) = COUNT(*) THEN SUM(p.team = me.team AND p.premade) END AS premade_mine, "
                         "CASE WHEN COUNT(p.premade) = COUNT(*) THEN SUM(p.team <> me.team AND p.premade) END AS premade_enemy "
                         "FROM battles b JOIN players me ON me.battle_id = b.id AND me.is_me "
                         "JOIN players p ON p.battle_id = b.id GROUP BY b.id")
        return {r["id"]: {k: r[k] for k in TEAM_NUMBERS} for r in rows}

    def battles(self):
        """All battles, with numbers counted from their players.

        "enemies": players of each nation in the enemy team, "player_brs": of each BR in both teams,
        "br_kd": [kills, deaths] of the players of each BR without the user, "my_place": place in the own team by score,
        "top_*" and "premade_*": players with the top BR and players in premade squads (None = unknown) in each team.
        """
        unknown = dict.fromkeys(TEAM_NUMBERS)
        with self.connect() as c:
            teams, br_kd, enemies, player_brs = self._team_numbers(c), self._br_kd(c), self._enemies(c), self._player_brs(c)
            rows = c.execute("SELECT id, file, started_at, level, mission, mode, result, time_played, country, setup_key, my_br, "
                             "battle_br, battle_min_br, delta_steps, delta, players_count, players_above, players_top, my_kills, "
                             "my_deaths, my_score, " + ", ".join(DETAILS) + " FROM battles ORDER BY started_at")
            return [{**dict(r), **teams.get(r["id"], unknown), "br_kd": br_kd.get(r["id"], {}),
                     "enemies": enemies.get(r["id"], {}), "player_brs": player_brs.get(r["id"], {})} for r in rows]

    def enemy_units(self):
        """Vehicles in the setups of the enemy team.

        "units" is a list of [nation, vehicle], "battles" maps a battle to {index in that list: players who had it}.
        """
        index, battles = {}, {}
        with self.connect() as c:
            for r in c.execute("SELECT p.battle_id, p.country, p.units FROM players me "
                               "JOIN players p ON p.battle_id = me.battle_id AND p.team <> me.team WHERE me.is_me"):
                counts = battles.setdefault(r["battle_id"], {})
                for unit in set(json.loads(r["units"])):
                    i = index.setdefault((r["country"], unit), len(index))
                    counts[i] = counts.get(i, 0) + 1
        return {"units": list(index), "battles": battles}

    def setups(self):
        with self.connect() as c:
            rows = [dict(r) for r in c.execute(
                "SELECT s.*, COUNT(b.id) AS battles FROM setups s LEFT JOIN battles b ON b.setup_key = s.key "
                "GROUP BY s.key ORDER BY battles DESC")]
        for r in rows:
            r["units"] = json.loads(r["units"])
        return rows

    def set_alias(self, key, alias):
        with self._lock, self.connect() as c:
            c.execute("UPDATE setups SET alias = ? WHERE key = ?", ((alias or "").strip() or None, key))

    # --- vehicle and map names --------------------------------------------------------
    def unit_names(self):
        # cleaned here and not when saved, so that it also works for the names already in the database
        with self.connect() as c:
            return {r["unit"]: unitnames.clean(r["name"]) for r in c.execute("SELECT unit, name FROM unit_names")}

    def unnamed_units(self):
        """Vehicles of the user's setups that have no name yet."""
        names = self.unit_names()
        return {u["unit"] for s in self.setups() for u in s["units"]} - names.keys()

    def save_unit_names(self, mapping):
        with self._lock, self.connect() as c:
            c.executemany("INSERT INTO unit_names(unit, name) VALUES (?, ?) "
                          "ON CONFLICT(unit) DO UPDATE SET name = excluded.name", mapping.items())

    def map_names(self):
        with self.connect() as c:
            return {r["level"]: unitnames.clean(r["name"]) for r in c.execute("SELECT level, name FROM map_names")}

    def unnamed_maps(self):
        """Maps of the battles that have no name yet. A winter map without its own name is shown with the name of the
        normal one, see mapName() in index.html."""
        names = self.map_names()
        with self.connect() as c:
            levels = {r["level"] for r in c.execute("SELECT DISTINCT level FROM battles WHERE level <> ''")}
        return {level for level in levels if level not in names and level.removesuffix("_snow") not in names}

    def save_map_names(self, mapping):
        with self._lock, self.connect() as c:
            c.executemany("INSERT INTO map_names(level, name) VALUES (?, ?) "
                          "ON CONFLICT(level) DO UPDATE SET name = excluded.name", mapping.items())
