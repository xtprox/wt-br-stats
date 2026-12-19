"""Version of the app. It is not stored in the code: it comes from git tags, see "Releases" in README.md."""
import subprocess
import sys
from pathlib import Path

from . import config

FILE = Path(__file__).with_name("version.txt")      # only in the exe, written by build_exe.py


def from_git(folder):
    """Version from the latest git tag: 0.1.1 on the tag v0.1.1 itself, 0.1.1-3-g0fad7f0 three commits later.

    "-dirty" at the end means uncommitted changes, "dev" that there is no git, repository or tag.
    """
    if not (folder / ".git").exists():      # otherwise git would look for a repository in the parent folders
        return "dev"
    try:
        r = subprocess.run(["git", "describe", "--tags", "--match", "v[0-9]*", "--dirty"],
                           cwd=folder, capture_output=True, text=True)
    except OSError:
        return "dev"
    return r.stdout.strip()[1:] or "dev"


def current():
    """Version of the running app."""
    if not getattr(sys, "frozen", False):
        return from_git(config.ROOT)
    try:
        return FILE.read_text(encoding="utf-8").strip() or "dev"
    except OSError:
        return "dev"
