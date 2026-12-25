"""Human-readable vehicle names from the public War Thunder datamine (units.csv)."""
import csv
import io
import logging
import re
import time
import urllib.request

URL = "https://raw.githubusercontent.com/gszabi99/War-Thunder-Datamine/master/lang.vromfs.bin_u/lang/units.csv"
COLUMNS = {"english": "<English>", "ukrainian": "<Ukrainian>",
           "german": "<German>", "french": "<French>", "polish": "<Polish>"}
# The game puts icons into some names, for example of captured vehicles; only its own font can show them.
ICONS = re.compile("[\u22e0\u2400-\u243f\u2580-\u25ff\u2622\ue000-\uf8ff]")
log = logging.getLogger(__name__)


def clean(name):
    return ICONS.sub("", name).strip() or name


def fetch(language="english", timeout=60):
    col = COLUMNS.get(language.lower(), "<English>")
    req = urllib.request.Request(URL, headers={"User-Agent": "wt-br-stats"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        text = r.read().decode("utf-8", "replace")
    reader = csv.DictReader(io.StringIO(text), delimiter=";")
    names = {}
    for row in reader:
        key = row.get("<ID|readonly|noverify>") or ""
        if key.endswith("_shop"):
            name = (row.get(col) or row.get("<English>") or "").strip()
            if name:
                names[key[:-5]] = name
    return names


def refresh(db, language="english"):
    """Download and save the names; returns how many, 0 = failed."""
    try:
        names = fetch(language)
    except Exception as e:  # network is optional
        log.warning("could not download vehicle names: %s", e)
        return 0
    if not names:
        log.warning("the downloaded file has no vehicle names, its format may have changed")
        return 0
    db.save_unit_names(names)
    db.set_meta("names_updated", str(int(time.time())))
    log.info("loaded %d vehicle names", len(names))
    return len(names)
