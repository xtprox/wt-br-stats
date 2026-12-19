"""Configuration: config.toml next to the project, with sensible defaults."""
import os
import sys
import tomllib
from dataclasses import dataclass
from pathlib import Path


def _root():
    """The folder for config.toml, the database and the log: the project, or the folder of wtbr.exe."""
    if getattr(sys, "frozen", False):       # set by PyInstaller, see build_exe.py
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


ROOT = _root()
PATH_HINT = r"Windows paths need single quotes, for example: db_path = 'D:\Games\wtbr.sqlite'"


class ConfigError(ValueError):
    """config.toml cannot be used; the message is meant for the user."""


def _default_replays_dir():
    local = os.environ.get("LOCALAPPDATA")
    if local:
        return str(Path(local) / "WarThunder" / "Replays")
    return str(Path.home() / "WarThunder" / "Replays")


@dataclass
class Config:
    replays_dir: str = ""
    scan_interval_sec: int = 150
    host: str = "127.0.0.1"
    port: int = 8787
    db_path: str = str(ROOT / "wtbr.sqlite")
    backup_dir: str = ""            # empty = next to the database
    backup_keep: int = 7            # how many daily copies to keep, 0 = no daily copies
    my_user_id: str = ""            # empty = take the replay author
    language: str = "en"            # dashboard language: wtbr/locales/<language>.json
    names_language: str = "english"
    log_file: str = str(ROOT / "wtbr.log")


def load(path=None):
    path = Path(path) if path else ROOT / "config.toml"
    cfg = Config(replays_dir=_default_replays_dir())
    if path.exists():
        with open(path, "rb") as f:
            try:
                data = tomllib.load(f)
            except ValueError as e:     # broken TOML or not UTF-8
                raise ConfigError("%s: %s\n%s" % (path, e, PATH_HINT)) from e
        for k, v in data.items():
            if hasattr(cfg, k):
                setattr(cfg, k, type(getattr(cfg, k))(v))
    for attr in ("replays_dir", "db_path", "log_file", "backup_dir"):
        # "D:\temp" in double quotes is valid TOML, but \t in it is a tab
        if any(ord(c) < 32 for c in getattr(cfg, attr)):
            raise ConfigError("%s: %s is not a valid path: %r\n%s" % (path, attr, getattr(cfg, attr), PATH_HINT))
    for attr in ("db_path", "log_file"):
        p = Path(os.path.expandvars(getattr(cfg, attr)))
        setattr(cfg, attr, str(p if p.is_absolute() else ROOT / p))
    db_folder = Path(cfg.db_path).parent
    cfg.backup_dir = str(ROOT / os.path.expandvars(cfg.backup_dir)) if cfg.backup_dir else str(db_folder)
    cfg.replays_dir = os.path.expandvars(cfg.replays_dir)
    return cfg
