"""Read battle data from War Thunder client replays (.wrpl)."""
import os
import re
import struct
from collections import Counter
from datetime import datetime, timedelta

from . import blk

# The game version is not in the replay, only the version of the replay format, which most game updates do not change.
TESTED_GAME = "2.63.0.32"       # the newest game version whose replays were checked with this parser
KNOWN_FORMATS = {101345, 101431}

MAGIC = 0x1000ACE5
FORMAT_POS = 0x004              # u32: version of the replay format
REZ_OFFSET_POS = 0x2AC          # u32: offset of the results BLK, 0 while the battle is running
SESSION_TYPE_POS = 0x2D8       # u32: 0x20 = random battle
START_TIME_POS = 0x38C         # u32: unix time of the battle start
GROUND_TYPES = {"tank", "light_tank", "medium_tank", "heavy_tank", "tank_destroyer", "SPAA", "spaa"}
NAVAL_HINTS = ("boat", "ship", "destroyer", "cruiser", "frigate", "battleship", "submarine")
STEP_LABELS = {0: "0.0", 1: "+0.3", 2: "+0.7", 3: "+1.0"}
FILENAME_TIME = re.compile(r"(\d{4})\.(\d{2})\.(\d{2}) (\d{2})\.(\d{2})\.(\d{2})")


class NotReady(Exception):
    """The replay has no results block yet (battle still running or file being written)."""


class Unsupported(Exception):
    """The replay is complete but holds no usable lineup data."""


def rank_to_br(rank):
    return round(rank / 3 + 1, 1)


def _cstr(d, off, size):
    return d[off:off + size].split(b"\0")[0].decode("utf-8", "replace")


def local_time(unix_time):
    return datetime.fromtimestamp(unix_time).isoformat(sep=" ", timespec="seconds")


def _start_time(d, path):
    """Unix time of the battle start from the header; None if the value makes no sense."""
    t = struct.unpack_from("<I", d, START_TIME_POS)[0]
    # 1_300_000_000 is 2011, before the game; a day is left for a wrong clock
    return t if 1_300_000_000 < t < os.path.getmtime(path) + 86400 else None


def _estimated_start(path, time_played):
    """For a header without the start time. The game names and writes a replay when the battle is over."""
    m = FILENAME_TIME.search(os.path.basename(path))
    end = datetime(*map(int, m.groups())) if m else datetime.fromtimestamp(os.path.getmtime(path))
    return (end - timedelta(seconds=time_played)).isoformat(sep=" ", timespec="seconds")


def _crafts(info):
    crafts = info.get("crafts_info") or {}
    items = [c for c in crafts.values() if isinstance(c, dict) and "name" in c]
    items.sort(key=lambda c: (-int(c.get("mrank", 0)), c.get("name", "")))
    return [{"unit": c["name"], "type": c.get("type", ""), "br": rank_to_br(int(c.get("mrank", 0))),
             "rank": int(c.get("rank", 0))} for c in items]


def _mode(units, level, mission):
    types = {u["type"] for u in units}
    if types & GROUND_TYPES:
        return "ground"
    if any(h in t.lower() for t in types for h in NAVAL_HINTS):
        return "naval"
    if types:
        return "air"
    return "air" if level.startswith("air_") or "_BfD" in mission else "ground"


def _premade(info, squads):
    """Is the player in a squad made by invitation, not by the matchmaker? None if the replay does not tell."""
    if "squad" not in info or "auto_squad" not in info:
        return None
    return not info["auto_squad"] and squads[info.get("team"), info["squad"]] > 1


def header(path):
    """Session type and start time, without reading the whole replay; None if this is not a replay."""
    with open(path, "rb") as f:
        d = f.read(START_TIME_POS + 4)
    if len(d) < START_TIME_POS + 4 or struct.unpack_from("<I", d, 0)[0] != MAGIC:
        return None
    return struct.unpack_from("<I", d, SESSION_TYPE_POS)[0], _start_time(d, path)


def read(path, my_user_id=None):
    with open(path, "rb") as f:
        d = f.read()
    if len(d) < 0x400 or struct.unpack_from("<I", d, 0)[0] != MAGIC:
        raise Unsupported("not a War Thunder replay")
    level = os.path.basename(_cstr(d, 8, 128)).replace(".bin", "")
    mission = _cstr(d, 8 + 128 + 260, 128)
    rez = struct.unpack_from("<I", d, REZ_OFFSET_POS)[0]
    if not rez or rez >= len(d):
        raise NotReady("no results block yet")

    res = blk.to_dict(blk.parse(d[rez:]))       # a failure here is an error, not Unsupported: the format may have changed

    me_id = str(my_user_id or res.get("authorUserId") or "")
    infos = (res.get("uiScriptsData") or {}).get("playersInfo") or {}
    infos = [v for v in infos.values() if isinstance(v, dict) and "mrank" in v]
    if not infos:
        raise Unsupported("results hold no player lineups")

    stats = res.get("player") or []
    if isinstance(stats, dict):
        stats = [stats]
    stats_by_id = {str(s.get("userId")): s for s in stats if isinstance(s, dict)}

    squads = Counter((p.get("team"), p.get("squad")) for p in infos)
    players, me, my_stats = [], None, {}
    for p in infos:
        uid = str(p.get("id"))
        s = stats_by_id.get(uid, {})
        units = _crafts(p)
        # no nickname, clan, squad or ID: other players are only counted
        players.append({
            "is_me": uid == me_id,
            "team": int(p.get("team", 0)), "country": str(p.get("country", "")).replace("country_", ""),
            "rank": int(p["mrank"]), "br": rank_to_br(int(p["mrank"])), "units": units,
            "kills": sum(int(s.get(k, 0)) for k in ("kills", "groundKills", "navalKills")),
            "deaths": int(s.get("deaths", 0)), "score": int(s.get("score", 0)),
            "premade": _premade(p, squads),
        })
        if uid == me_id:
            me, my_stats = players[-1], s

    if me is None:
        raise Unsupported("player %s not found in this replay" % me_id)

    max_rank = max(p["rank"] for p in players)
    min_rank = min(p["rank"] for p in players)
    steps = max_rank - me["rank"]
    status = res.get("status")
    time_played = round(float(res.get("timePlayed", 0) or 0))
    start_time = _start_time(d, path)
    return {
        "file": os.path.basename(path),
        "replay_format": struct.unpack_from("<I", d, FORMAT_POS)[0],
        "start_time": start_time,
        "started_at": local_time(start_time) if start_time else _estimated_start(path, time_played),
        "level": level,
        "mission": mission,
        "session_type": struct.unpack_from("<I", d, SESSION_TYPE_POS)[0],
        "mode": _mode(me["units"], level, mission),
        "result": {"success": "win", "fail": "loss"}.get(status, "unknown"),
        "time_played": time_played,
        "my_user_id": me_id,
        "country": me["country"],
        "my_rank": me["rank"],
        "my_br": me["br"],
        "battle_br": rank_to_br(max_rank),
        "battle_min_br": rank_to_br(min_rank),
        "delta_steps": steps,
        "delta": STEP_LABELS.get(steps, "%+.1f" % (steps / 3)),
        "players_count": len(players),
        "players_above": sum(1 for p in players if p["rank"] > me["rank"]),
        "players_top": sum(1 for p in players if p["rank"] == max_rank),
        "my_kills": me["kills"], "my_deaths": me["deaths"], "my_score": me["score"],
        "my_assists": int(my_stats.get("assists", 0)), "my_captures": int(my_stats.get("captureZone", 0)),
        "my_missile_evades": int(my_stats.get("missileEvades", 0)),
        "my_shell_intercepts": int(my_stats.get("shellIntgerceptions", 0)),      # the typo is in the replay
        "units": me["units"],
        "players": players,
    }
