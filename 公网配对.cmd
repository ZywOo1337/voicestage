@echo off
setlocal
cd /d "%~dp0"
set PYTHONUTF8=1
set NO_BROWSER=
".venv\Scripts\python.exe" start_pair.py
if errorlevel 1 pause
