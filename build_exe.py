"""Build the Windows version that needs no Python: python build_exe.py -> dist/wtbr-<version>-windows-<arch>.zip
and its checksum, the same name with .sha256 at the end.

PyInstaller is needed only here, the app itself stays on the standard library. It is installed from requirements.txt
into a temporary venv, which is removed after the build.
"""
import hashlib
import os
import platform
import shutil
import subprocess
import sys
import tempfile
import venv
from pathlib import Path

from wtbr import version

ROOT = Path(__file__).resolve().parent
# file in the project -> name in the archive
EXTRA_FILES = {"config.example.toml": "config.example.toml", "README.md": "README.md", "LICENSE": "LICENSE.txt"}


def build_python(folder):
    """Python of a new venv in the folder, with PyInstaller in it."""
    print("installing PyInstaller into a temporary venv...", flush=True)
    venv.create(folder, with_pip=True)
    python = folder / "Scripts" / "python.exe"
    subprocess.run([python, "-m", "pip", "install", "--quiet", "--disable-pip-version-check",
                    "-r", ROOT / "requirements.txt"], check=True)
    return python


def build(python, work, app_version):
    """Run PyInstaller in the work folder and return the folder with the finished app."""
    version_file = work / version.FILE.name     # the exe has no git to ask
    version_file.write_text(app_version, encoding="utf-8")
    data = ["--add-data", "%s%swtbr" % (version_file, os.pathsep)]
    for folder in ("locales", "static"):
        data += ["--add-data", "%s%s%s" % (ROOT / "wtbr" / folder, os.pathsep, "wtbr/" + folder)]
    # A folder instead of a single exe: it starts faster, antivirus programs complain less
    # and translations can be edited in _internal/wtbr/locales.
    subprocess.run([python, "-m", "PyInstaller", "--onedir", "--console", "--noconfirm", "--log-level", "WARN",
                    "--name", "wtbr", "--paths", ROOT, *data,
                    "--distpath", work / "dist", "--workpath", work / "work", "--specpath", work,
                    ROOT / "wtbr_exe.py"], check=True)
    app = work / "dist" / "wtbr"
    for source, name in EXTRA_FILES.items():
        shutil.copy(ROOT / source, app / name)
    # the archive contains Python itself, and its license has to go with it
    shutil.copy(Path(sys.base_prefix, "LICENSE.txt"), app / "LICENSE-Python.txt")
    return app


def write_checksum(archive):
    """Write the SHA-256 of the archive to <archive>.sha256, in the format of sha256sum, and return the new file."""
    archive = Path(archive)
    with archive.open("rb") as f:
        digest = hashlib.file_digest(f, "sha256").hexdigest()
    checksum = archive.with_name(archive.name + ".sha256")
    checksum.write_text("%s  %s\n" % (digest, archive.name), encoding="utf-8", newline="\n")
    return checksum


def main():
    if sys.platform != "win32":
        sys.exit("wtbr.exe can only be built on Windows")
    app_version = version.from_git(ROOT)
    # built in a temporary folder, so a config or a database from the project cannot get into the archive
    with tempfile.TemporaryDirectory(prefix="wtbr-build-", ignore_cleanup_errors=True) as tmp:
        python = build_python(Path(tmp, "venv"))
        print("building wtbr.exe...", flush=True)
        app = build(python, Path(tmp), app_version)
        subprocess.run([app / "wtbr.exe", "--help"], check=True, stdout=subprocess.DEVNULL)
        name = "wtbr-%s-windows-%s" % (app_version, platform.machine().lower())
        archive = shutil.make_archive(str(ROOT / "dist" / name), "zip", app.parent, app.name)
    print("%s (%.1f MB)" % (archive, os.path.getsize(archive) / 1e6))
    print(write_checksum(archive))


if __name__ == "__main__":
    main()
