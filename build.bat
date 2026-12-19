@echo off
rem Builds the Windows version without Python: dist\wtbr-<version>-windows-<arch>.zip. Needs Python 3.11+ and internet access.
cd /d "%~dp0"
python build_exe.py
set result=%errorlevel%
if not %result%==0 echo The build failed, see the messages above.
rem The window stays open after a double click, so that the result can be read.
pause
exit /b %result%
