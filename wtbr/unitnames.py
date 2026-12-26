"""Human-readable vehicle and map names from the public War Thunder datamine (units.csv, missions_locations.csv)."""
import csv
import io
import logging
import re
import time
import urllib.request

URL = "https://raw.githubusercontent.com/gszabi99/War-Thunder-Datamine/master/lang.vromfs.bin_u/lang/%s.csv"
COLUMNS = {"english": "<English>", "ukrainian": "<Ukrainian>",
           "german": "<German>", "french": "<French>", "polish": "<Polish>"}
# The game puts icons into some names, for example of captured vehicles; only its own font can show them.
ICONS = re.compile("[\u22e0\u2400-\u243f\u2580-\u25ff\u2622\ue000-\uf8ff]")
# Some Ukrainian names in the game files are in Russian: letters and endings that Ukrainian does not have.
RUSSIAN = re.compile(r"[ыэъё]|ск(ий|ая|ое|ие)\b", re.I)
# Our own map names, for the ones that the game files do not have or have in Russian.
OWN_MAPS = {"ukrainian": {"avg_rheinland_snow": "Різдвяний Кельн", "air_northern_islands": "Північні острови"}}
# Winter maps without a name of their own, or with the name of the normal map: that name and this word are used.
WINTER_MAPS = ("avg_ardennes_snow", "avg_poland_snow", "avg_sector_montmedy_snow", "avg_soviet_suburban_snow")
WINTER = {"english": "winter", "ukrainian": "зима", "german": "Winter", "french": "hiver", "polish": "zima"}
log = logging.getLogger(__name__)


def clean(name):
    return ICONS.sub("", name).strip() or name


def _download(file, language, timeout):
    """(ID, name) of every row of the file; the English name if there is none in this language."""
    col = COLUMNS.get(language.lower(), "<English>")
    req = urllib.request.Request(URL % file, headers={"User-Agent": "wt-br-stats"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        text = r.read().decode("utf-8", "replace")
    for row in csv.DictReader(io.StringIO(text), delimiter=";"):
        name = (row.get(col) or row.get("<English>") or "").strip()
        if RUSSIAN.search(name):
            name = (row.get("<English>") or "").strip()
        if name:
            yield row.get("<ID|readonly|noverify>") or "", name


def fetch(language="english", timeout=60):
    return {key.removesuffix("_shop"): name for key, name in _download("units", language, timeout) if key.endswith("_shop")}


def fetch_maps(language="english", timeout=60):
    """The keys are the levels of the replays, for example avg_greece."""
    names = {key.removeprefix("location/"): name
             for key, name in _download("missions_locations", language, timeout) if key.startswith("location/")}
    if not names:       # the file format has changed, refresh() reports it
        return names
    language = language.lower()
    for level in WINTER_MAPS:
        base = names.get(level.removesuffix("_snow"))
        if base and names.get(level, base) == base:     # the game may get a real name later
            names[level] = "%s (%s)" % (base, WINTER.get(language, WINTER["english"]))
    return names | OWN_MAPS.get(language, {})


def _refresh(db, kind, download, save, meta_key):
    try:
        names = download()
    except Exception as e:  # network is optional
        log.warning("could not download %s names: %s", kind, e)
        return 0
    if not names:
        log.warning("the downloaded file has no %s names, its format may have changed", kind)
        return 0
    save(names)
    db.set_meta(meta_key, str(int(time.time())))
    log.info("loaded %d %s names", len(names), kind)
    return len(names)


def refresh(db, language="english"):
    """Download and save the vehicle names; returns how many, 0 = failed."""
    return _refresh(db, "vehicle", lambda: fetch(language), db.save_unit_names, "names_updated")


def refresh_maps(db, language="english"):
    """The same for the map names."""
    return _refresh(db, "map", lambda: fetch_maps(language), db.save_map_names, "map_names_updated")
