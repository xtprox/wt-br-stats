"""SQLite storage."""
import hashlib
import json
import sqlite3
import threading
from datetime import datetime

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


def setup_key(country, mode, units):
    ids = sorted(u["unit"] for u in units)
    return hashlib.sha1(json.dumps([country, mode, ids]).encode()).hexdigest()[:12]


class Database:
    def __init__(self, path):
        self.path = path
        self._lock = threading.Lock()
        with self.connect() as c:
            c.executescript(SCHEMA)

    def connect(self):
        c = sqlite3.connect(self.path, timeout=30)
        c.row_factory = sqlite3.Row
        c.execute("PRAGMA foreign_keys = ON")
        return c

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

    def set_meta(self, key, value):
        with self._lock, self.connect() as c:
            c.execute("INSERT INTO meta(key, value) VALUES (?, ?) "
                      "ON CONFLICT(key) DO UPDATE SET value = excluded.value", (key, value))

    def meta(self):
        with self.connect() as c:
            return {r["key"]: r["value"] for r in c.execute("SELECT key, value FROM meta")}

    def version(self):
        """Changes whenever a battle is saved (ids are never reused) or vehicle names are first loaded."""
        with self.connect() as c:
            return "%d-%d" % tuple(c.execute("SELECT (SELECT COALESCE(MAX(id), 0) FROM battles), "
                                             "(SELECT COUNT(*) FROM unit_names)").fetchone())

    # --- battles -----------------------------------------------------------
    def save_battle(self, b):
        key = setup_key(b["country"], b["mode"], b["units"])
        with self._lock, self.connect() as c:
            c.execute("INSERT INTO setups(key, country, mode, br, units) VALUES (?,?,?,?,?) "
                      "ON CONFLICT(key) DO UPDATE SET br=excluded.br, units=excluded.units",
                      (key, b["country"], b["mode"], b["my_br"], json.dumps(b["units"])))
            c.execute("DELETE FROM battles WHERE file = ?", (b["file"],))
            cols = ["file", "started_at", "level", "mission", "mode", "result", "time_played", "my_user_id",
                    "country", "my_br", "battle_br", "battle_min_br", "delta_steps", "delta", "players_count",
                    "players_above", "players_top", "my_kills", "my_deaths", "my_score"]
            cur = c.execute("INSERT INTO battles(%s, setup_key) VALUES (%s, ?)" % (",".join(cols), ",".join("?" * len(cols))),
                            [b[k] for k in cols] + [key])
            bid = cur.lastrowid
            c.executemany("INSERT INTO players(battle_id, user_id, name, clan, team, country, br, units, kills, deaths, score) "
                          "VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                          [(bid, p["user_id"], p["name"], p["clan"], p["team"], p["country"], p["br"],
                            json.dumps([u["unit"] for u in p["units"]]), p["kills"], p["deaths"], p["score"])
                           for p in b["players"]])
        return bid

    def battles(self):
        with self.connect() as c:
            return [dict(r) for r in c.execute(
                "SELECT id, file, started_at, level, mission, mode, result, time_played, country, setup_key, my_br, "
                "battle_br, battle_min_br, delta_steps, delta, players_count, players_above, players_top, my_kills, "
                "my_deaths, my_score FROM battles ORDER BY started_at")]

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

    # --- unit names --------------------------------------------------------
    def unit_names(self):
        with self.connect() as c:
            return {r["unit"]: r["name"] for r in c.execute("SELECT unit, name FROM unit_names")}

    def save_unit_names(self, mapping):
        with self._lock, self.connect() as c:
            c.executemany("INSERT INTO unit_names(unit, name) VALUES (?, ?) "
                          "ON CONFLICT(unit) DO UPDATE SET name = excluded.name", mapping.items())
