"""Build the Windows version that needs no Python: python build_exe.py -> dist/wtbr-<version>-windows-<arch>.zip
and its checksum, the same name with .sha256 at the end.

PyInstaller is needed only here, the app itself stays on the standard library. It is installed from requirements.txt
into a temporary venv, which is removed after the build.

With the environment variable PYINSTALLER_COMPILE_BOOTLOADER set, the bootloader (the program that wtbr.exe starts with)
is compiled here instead of taken ready-made from PyInstaller. Some antivirus programs distrust the ready-made one,
because malware uses it too. It needs Visual Studio with C++, the build on GitHub (build.yml) has it.
"""
import hashlib
import os
import platform
import re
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
# shown by Windows in the properties of wtbr.exe
VERSION_INFO = """VSVersionInfo(
  ffi=FixedFileInfo(filevers=%(numbers)r, prodvers=%(numbers)r, mask=0x3f, flags=0x0, OS=0x40004, fileType=0x1),
  kids=[
    StringFileInfo([StringTable("040904B0", [%(strings)s])]),
    VarFileInfo([VarStruct("Translation", [1033, 1200])])
  ]
)
"""


def build_python(folder):
    """Python of a new venv in the folder, with PyInstaller in it."""
    print("installing PyInstaller into a temporary venv...", flush=True)
    venv.create(folder, with_pip=True)
    python = folder / "Scripts" / "python.exe"
    options = []
    if os.environ.get("PYINSTALLER_COMPILE_BOOTLOADER"):
        print("the bootloader will be compiled", flush=True)
        # from the source package, and not from a wheel that pip has built or downloaded before
        options = ["--no-binary=pyinstaller", "--no-cache-dir"]
    subprocess.run([python, "-m", "pip", "install", "--quiet", "--disable-pip-version-check", *options,
                    "-r", ROOT / "requirements.txt"], check=True)
    return python


def version_info(app_version):
    """Text of the PyInstaller version file: 0.1.1-3-g0fad7f0 becomes 0.1.1.0 in the fields that hold only numbers."""
    match = re.match(r"(\d+)\.(\d+)\.(\d+)", app_version)
    numbers = tuple(int(n) for n in match.groups()) + (0,) if match else (0, 0, 0, 0)
    copyright_line = re.search(r"^Copyright .*$", (ROOT / "LICENSE").read_text(encoding="utf-8"), re.M).group()
    strings = {"ProductName": "wt-br-stats", "ProductVersion": app_version, "FileVersion": app_version,
               "FileDescription": "wt-br-stats: battle rating statistics for War Thunder",
               "InternalName": "wtbr", "OriginalFilename": "wtbr.exe", "LegalCopyright": copyright_line}
    return VERSION_INFO % {"numbers": numbers,
                           "strings": ", ".join("StringStruct(%r, %r)" % item for item in strings.items())}


def build(python, work, app_version):
    """Run PyInstaller in the work folder and return the folder with the finished app."""
    version_file = work / version.FILE.name     # the exe has no git to ask
    version_file.write_text(app_version, encoding="utf-8")
    data = ["--add-data", "%s%swtbr" % (version_file, os.pathsep)]
    for folder in ("locales", "static"):
        data += ["--add-data", "%s%s%s" % (ROOT / "wtbr" / folder, os.pathsep, "wtbr/" + folder)]
    info_file = work / "version_info.txt"
    info_file.write_text(version_info(app_version), encoding="utf-8")
    # A folder instead of a single exe: it starts faster, antivirus programs complain less
    # and translations can be edited in _internal/wtbr/locales.
    subprocess.run([python, "-m", "PyInstaller", "--onedir", "--console", "--noconfirm", "--log-level", "WARN",
                    "--name", "wtbr", "--paths", ROOT, *data, "--version-file", info_file,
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
