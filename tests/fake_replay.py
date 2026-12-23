"""Made-up .wrpl files for the tests: the real format, but no real players."""
import os
import struct
import time

from wtbr import replay

ME = "1001"


def _uleb(n):
    out = bytearray()
    while True:
        out.append(n & 0x7F | (0x80 if n > 0x7F else 0))
        n >>= 7
        if not n:
            return bytes(out)


def encode_blk(tree):
    """The reverse of blk.to_dict(blk.parse(data)): dicts become blocks, lists of dicts or strings repeated keys."""
    names, pdata, params, blocks = [], bytearray(), bytearray(), []

    def name_id(s):
        if s not in names:
            names.append(s)
        return names.index(s)

    def add_data(raw):
        pdata.extend(raw)
        return struct.pack("<I", len(pdata) - len(raw))

    def param(key, v):
        if isinstance(v, bool):
            t, raw = 9, struct.pack("<I", v)
        elif isinstance(v, str):        # the game uses both ways to store strings
            t, raw = 1, struct.pack("<I", 0x80000000 | names.index(v)) if v in names else add_data(v.encode() + b"\0")
        elif isinstance(v, int):
            t, raw = (2, struct.pack("<i", v)) if -2**31 <= v < 2**31 else (0xC, add_data(struct.pack("<q", v)))
        elif isinstance(v, float):
            t, raw = 3, struct.pack("<f", v)
        else:
            is_float = isinstance(v[0], float)
            t = {(2, True): 4, (3, True): 5, (4, True): 6, (12, True): 0xB, (2, False): 7, (3, False): 8}[len(v), is_float]
            raw = add_data(struct.pack("<%d%s" % (len(v), "f" if is_float else "i"), *v))
        params.extend(struct.pack("<I", name_id(key) | t << 24) + raw)

    # breadth first, so that the children of every block are next to each other
    queue = [(None, tree)]
    for name, node in queue:
        items = [(k, x) for k, v in node.items()
                 for x in (v if isinstance(v, list) and (not v or isinstance(v[0], (dict, str))) else [v])]
        plain, children = ([i for i in items if isinstance(i[1], dict) is d] for d in (False, True))
        for k, v in plain:
            param(k, v)
        blocks.append(_uleb(0 if name is None else name_id(name) + 1) + _uleb(len(plain)) + _uleb(len(children))
                      + (_uleb(len(queue)) if children else b""))
        queue += children
    names_raw = b"".join(n.encode() + b"\0" for n in names)
    return (b"\x01" + _uleb(len(names)) + _uleb(len(names_raw)) + names_raw + _uleb(len(blocks))
            + _uleb(len(params) // 8) + _uleb(len(pdata)) + pdata + params + b"".join(blocks))


def player(uid, rank, team=1, country="ussr", units=(("tank_a", "medium_tank"),), squad=None,
           auto_squad=True, **stats):
    """rank is the economic rank: BR = rank / 3 + 1, so 31 is 11.3. Without a squad the player is alone in one."""
    return {"squad": int(uid) if squad is None else squad, "auto_squad": auto_squad,
            "id": uid, "rank": rank, "team": team, "country": country, "units": units, "stats": stats}


def default_players():
    return [player(ME, 31, kills=1, groundKills=4, deaths=2, score=900),
            player("1002", 30), player("2001", 33, team=2, country="germany"),
            player("2002", 33, team=2, country="germany"), player("2003", 30, team=2, country="usa")]


def results(players, status="success"):
    """The tree of the results block. status=None: the author left before the end."""
    tree = {"status": status, "timePlayed": 600.4, "authorUserId": ME, "author": "player_" + ME,
            "player": [{"userId": p["id"], "team": p["team"], **p["stats"]} for p in players],
            "uiScriptsData": {"playersInfo": {"__int_" + p["id"]: {
                "id": int(p["id"]), "name": "player_" + p["id"], "clanTag": "", "team": p["team"],
                "country": "country_" + p["country"], "mrank": p["rank"], "squad": p["squad"], "auto_squad": p["auto_squad"],
                "crafts_info": {"item%d" % i: {"name": name, "type": kind, "mrank": p["rank"] - i, "rank": 7}
                                for i, (name, kind) in enumerate(p["units"])},
            } for p in players}}}
    if status is None:
        del tree["status"]
    return tree


def write(folder, name="#2026.12.18 20.00.00.wrpl", players=None, status="success", block=None, age=3600,
          level="levels/avg_greece.bin", mission="greece_Dom", session_type=0x20, start=0,
          replay_format=max(replay.KNOWN_FORMATS)):
    """Write a replay `age` seconds old and return its path. block=b"" means that the battle is still running.

    start is the unix time of the battle start, 0 = unknown.
    """
    if block is None:
        block = encode_blk(results(default_players() if players is None else players, status))
    head = bytearray(0x400)
    struct.pack_into("<I", head, 0, replay.MAGIC)
    struct.pack_into("<I", head, 4, replay_format)
    head[8:8 + len(level)] = level.encode()
    head[0x18C:0x18C + len(mission)] = mission.encode()
    struct.pack_into("<I", head, 0x2AC, len(head) if block else 0)
    struct.pack_into("<I", head, 0x2D8, session_type)
    struct.pack_into("<I", head, 0x38C, start)
    path = os.path.join(folder, name)
    with open(path, "wb") as f:
        f.write(head + block)
    os.utime(path, (time.time() - age,) * 2)
    return path
