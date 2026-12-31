"""Looks for a newer release of the app on GitHub. Not with check_updates = false in config.toml."""
import json
import logging
import re
import time
import urllib.request

# the newest published release, without drafts and pre-releases
URL = "https://api.github.com/repos/xtprox/wt-br-stats/releases/latest"
PAUSE_SEC = 24 * 3600
log = logging.getLogger(__name__)


def number(version):
    """(1, 0, 2) for v1.0.2, 1.0.2 and 1.0.2-3-g0fad7f0 (3 commits later), None for dev."""
    m = re.match(r"v?(\d{1,9})\.(\d{1,9})\.(\d{1,9})(?![\d.])", version)
    return m and tuple(map(int, m.groups()))


def fetch(timeout=30):
    """Tag of the latest release. The request holds nothing about the user, not even the version of the app."""
    req = urllib.request.Request(URL, headers={"User-Agent": "wt-br-stats", "Accept": "application/vnd.github+json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        tag = json.load(r)["tag_name"]
    if not number(tag):
        raise ValueError("unexpected release tag %r" % tag)
    return tag


class ReleaseCheck:
    def __init__(self, db, version):
        self.db = db
        self.version = version

    def update(self):
        """Ask GitHub, at most once a day, also after a restart or a failure."""
        if not number(self.version):        # nothing to compare with
            return
        now, last = time.time(), float(self.db.meta().get("release_checked") or 0)
        if 0 <= now - last < PAUSE_SEC:     # "0 <=": a clock that was set back does not block the check
            return
        self.db.set_meta("release_checked", str(int(now)))
        try:
            tag = fetch()
        except Exception as e:              # network is optional
            log.warning("could not check for a new release: %s", e)
            return
        self.db.set_meta("latest_release", tag)
        if self.newer(tag):
            log.info("a new release is available: %s", tag)

    def newer(self, tag):
        """The version in the tag without "v" if it is newer than this app, otherwise an empty string."""
        new, own = number(tag or ""), number(self.version)
        return tag.removeprefix("v") if new and own and new > own else ""
