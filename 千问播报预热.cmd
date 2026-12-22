@echo off
setlocal
cd /d "%~dp0"
set "PYTHONUTF8=1"
".venv\Scripts\python.exe" -u -m tts.qwen_warm
if errorlevel 1 pause
