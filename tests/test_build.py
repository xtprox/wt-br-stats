"""Version of the app and of the Windows build."""
import shutil
import subprocess
import sys
import unittest
from pathlib import Path
from unittest import mock

from wtbr import version

from .test_db import DbTestCase


class VersionTest(DbTestCase):
    def git(self, *args):
        subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com", "-c", "commit.gpgsign=false",
                        "-c", "tag.gpgsign=false", *args], cwd=self.dir, check=True, capture_output=True)

    def version(self):
        return version.from_git(Path(self.dir))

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

    def test_exe_reads_the_version_from_its_file(self):
        file = Path(self.dir, "version.txt")
        with mock.patch.object(sys, "frozen", True, create=True), mock.patch.object(version, "FILE", file):
            self.assertEqual(version.current(), "dev")
            file.write_text("0.1.1")
            self.assertEqual(version.current(), "0.1.1")
