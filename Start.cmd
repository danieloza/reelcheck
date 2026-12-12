@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Brakuje srodowiska Pythona. Uruchom Instaluj.cmd.
  pause
  exit /b 1
)
".venv\Scripts\python.exe" -X utf8 -m server.start %*
if errorlevel 1 pause
