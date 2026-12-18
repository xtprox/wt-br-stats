"""Dashboard translations: locales/<code>.json, with English filling any gaps."""
import json
import logging
import re
from pathlib import Path

LOCALES_DIR = Path(__file__).resolve().parent / "locales"
DEFAULT = "en"
BLOCKED = {"ru"}                # Russian is deliberately not supported
CODE = re.compile(r"[a-z]{2,3}(-[A-Za-z]{2,4})?")
log = logging.getLogger(__name__)


def _read(code):
    # utf-8-sig: Windows editors may add a BOM
    data = json.loads((LOCALES_DIR / (code + ".json")).read_text(encoding="utf-8-sig"))
    if not isinstance(data, dict):
        raise ValueError("the file must hold a JSON object")
    return data


def _valid(value, default):
    if isinstance(default, dict):       # plural forms; "other" is the required fallback
        return isinstance(value, dict) and "other" in value and all(isinstance(v, str) for v in value.values())
    return isinstance(value, str)


def available():
    """Language codes that have a file in locales, sorted."""
    return sorted(p.stem for p in LOCALES_DIR.glob("*.json")
                  if CODE.fullmatch(p.stem) and p.stem.split("-")[0] not in BLOCKED)


def load(code=DEFAULT):
    """Return (language code, strings). Any problem falls back to English."""
    strings = _read(DEFAULT)
    # Windows opens pt-BR.json for "pt-br" too; use the spelling of the file name
    code = next((c for c in available() if c.lower() == code.lower()), code)
    if code == DEFAULT:
        return DEFAULT, strings
    if not CODE.fullmatch(code) or code.split("-")[0] in BLOCKED:
        log.warning("language %r is not supported, using English", code)
        return DEFAULT, strings
    try:
        custom = _read(code)
    except (OSError, ValueError) as e:
        log.warning("cannot load translation %r, using English: %s", code, e)
        return DEFAULT, strings
    for key, value in custom.items():
        if key in strings and _valid(value, strings[key]):
            strings[key] = value
        else:
            log.warning("translation %r: ignoring unknown or invalid key %r", code, key)
    return code, strings
