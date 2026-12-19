"""Build the Windows version that needs no Python: python build_exe.py -> dist/wtbr-<version>-windows-<arch>.zip

PyInstaller is needed only here, the app itself stays on the standard library. It is installed from requirements.txt
into a temporary venv, which is removed after the build.
"""
import os
import platform
import shutil
import subprocess
import sys
import tempfile
import venv
from pathlib import Path

ROOT = Path(__file__).resolve().parent
# file in the project -> name in the archive
EXTRA_FILES = {"config.example.toml": "config.example.toml", "README.md": "README.md", "LICENSE": "LICENSE.txt"}


def version(folder=ROOT):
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


def build_python(folder):
    """Python of a new venv in the folder, with PyInstaller in it."""
    print("installing PyInstaller into a temporary venv...", flush=True)
    venv.create(folder, with_pip=True)
    python = folder / "Scripts" / "python.exe"
    subprocess.run([python, "-m", "pip", "install", "--quiet", "--disable-pip-version-check",
                    "-r", ROOT / "requirements.txt"], check=True)
    return python


def build(python, work):
    """Run PyInstaller in the work folder and return the folder with the finished app."""
    data = []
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


def main():
    if sys.platform != "win32":
        sys.exit("wtbr.exe can only be built on Windows")
    # built in a temporary folder, so a config or a database from the project cannot get into the archive
    with tempfile.TemporaryDirectory(prefix="wtbr-build-", ignore_cleanup_errors=True) as tmp:
        python = build_python(Path(tmp, "venv"))
        print("building wtbr.exe...", flush=True)
        app = build(python, Path(tmp))
        subprocess.run([app / "wtbr.exe", "--help"], check=True, stdout=subprocess.DEVNULL)
        name = "wtbr-%s-windows-%s" % (version(), platform.machine().lower())
        archive = shutil.make_archive(str(ROOT / "dist" / name), "zip", app.parent, app.name)
    print("%s (%.1f MB)" % (archive, os.path.getsize(archive) / 1e6))


if __name__ == "__main__":
    main()
