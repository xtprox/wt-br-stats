@echo off
rem Starts the scanner and the dashboard (http://localhost:8787/) without a console window.
cd /d "%~dp0"
start "" pythonw -m wtbr run
