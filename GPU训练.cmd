@echo off
setlocal
cd /d "%~dp0"
set "PYTHONUTF8=1"
set "PYTHONNOUSERSITE=1"
set "PYTHONDONTWRITEBYTECODE=1"
set "HF_HUB_OFFLINE=1"
if not exist ".venv-gpu\Scripts\python.exe" (
    echo Missing .venv-gpu. See README.md.
    pause
    exit /b 1
)
for /f "tokens=1,* delims==" %%A in ('findstr /b "home " ".venv-gpu\pyvenv.cfg"') do set "GPUHOME=%%B"
for /f "tokens=* delims= " %%D in ("%GPUHOME%") do set "GPUHOME=%%D"
set "PATH=%GPUHOME%;%GPUHOME%\Library\bin;%GPUHOME%\Scripts;%PATH%"
".venv-gpu\Scripts\python.exe" -u gpu_train.py %*
if errorlevel 1 (
    pause
    exit /b 1
)
if "%~1"=="" pause
