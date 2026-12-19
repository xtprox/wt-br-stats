"""Version of the Windows build."""
import shutil
import subprocess
import unittest
from pathlib import Path
from unittest import mock

import build_exe

from .test_db import DbTestCase


class VersionTest(DbTestCase):
    def git(self, *args):
        subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com", "-c", "commit.gpgsign=false",
                        "-c", "tag.gpgsign=false", *args], cwd=self.dir, check=True, capture_output=True)

    def version(self):
        return build_exe.version(Path(self.dir))

    @unittest.skipUnless(shutil.which("git"), "needs git")
    def test_version_comes_from_the_tag(self):
        file = Path(self.dir, "a.txt")
        file.write_text("1")
        self.git("init", "-q")
        self.git("add", "a.txt")
        self.git("commit", "-q", "-m", "one")
        self.assertEqual(self.version(), "dev")         # no tags yet
        self.git("tag", "v0.1.1")
        self.assertEqual(self.version(), "0.1.1")
        file.write_text("22")
        self.assertEqual(self.version(), "0.1.1-dirty")
        self.git("commit", "-q", "-a", "-m", "two")
        self.git("tag", "other")                        # not a version
        self.assertRegex(self.version(), r"^0\.1\.1-1-g[0-9a-f]+$")

    def test_without_git(self):
        self.assertEqual(self.version(), "dev")         # for example a downloaded source archive
        Path(self.dir, ".git").mkdir()
        with mock.patch("subprocess.run", side_effect=FileNotFoundError):
            self.assertEqual(self.version(), "dev")
