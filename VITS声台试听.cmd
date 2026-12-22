@echo off
setlocal
set "VOICE_ENGINE=vits"
cd /d "%~dp0"
set "PYTHONUTF8=1"
".venv\Scripts\python.exe" start_best.py
if errorlevel 1 pause
