@echo off
setlocal
cd /d "%~dp0"
set "PYTHONUTF8=1"
set VOICE_VIEW=show.html
set VOICE_QWEN_SIZE=1.7B
".venv\Scripts\python.exe" start_best.py
if errorlevel 1 pause



