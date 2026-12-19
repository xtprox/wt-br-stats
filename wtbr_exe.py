"""Entry point of wtbr.exe, see build_exe.py. From source use python -m wtbr."""
import ctypes
import sys
import traceback

from wtbr.__main__ import main


def own_console():
    """True if the console window was opened for this process only, for example by a double click."""
    return ctypes.windll.kernel32.GetConsoleProcessList((ctypes.c_uint * 2)(), 2) == 1


def run():
    try:
        code = main()
    except Exception:
        traceback.print_exc()
        code = 1
    if code and own_console():      # otherwise the window closes before the error can be read
        input("\nPress Enter to close this window.")
    return code


if __name__ == "__main__":
    sys.exit(run())
