@echo off
rem Starts the scanner and the dashboard (http://localhost:8787/) in its own console window. Closing the window stops the app.
cd /d "%~dp0"
rem The window stays open if the app fails to start, so that the error can be read.
start "wt-br-stats" cmd /c "python -m wtbr run || pause"
