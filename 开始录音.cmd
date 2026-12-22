@echo off
cd /d "%~dp0"
set VOICE_VIEW=#studio
set PYTHONUTF8=1
".venv\Scripts\python.exe" app.py
if errorlevel 1 pause
