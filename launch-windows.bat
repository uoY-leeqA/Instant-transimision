@echo off
setlocal
cd /d "%~dp0"
if not exist .venv\Scripts\python.exe (
  py -3.11 -m venv .venv
  if errorlevel 1 goto fail
)
set "PYGAME_HIDE_SUPPORT_PROMPT=1"
fc /b requirements.txt .venv\instant-transmission-requirements >nul 2>nul
if errorlevel 1 (
  .venv\Scripts\python.exe -m pip install --upgrade pip
  if errorlevel 1 goto fail
  .venv\Scripts\python.exe -m pip install -r requirements.txt
  if errorlevel 1 goto fail
  copy /y requirements.txt .venv\instant-transmission-requirements >nul
)
.venv\Scripts\python.exe run.py
if errorlevel 1 goto fail
exit /b 0
:fail
echo Setup or launch failed. See the README or the error above.
pause
exit /b 1
