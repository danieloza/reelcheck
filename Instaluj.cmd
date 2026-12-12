@echo off
setlocal
cd /d "%~dp0"
where uv.exe >nul 2>nul || (
  echo Wymagany jest uv. Instrukcja jest w pliku README.md.
  pause
  exit /b 1
)
if not exist ".venv\Scripts\python.exe" (
  uv venv --python 3.12 .venv || goto failure
)
uv pip install --python .venv\Scripts\python.exe -r requirements.txt || goto failure
".venv\Scripts\python.exe" -X utf8 scripts\prepare_audio.py || goto failure
echo Gotowe. Uruchom Start.cmd.
pause
exit /b 0
:failure
echo Instalacja nie powiodla sie. Sprawdz komunikat powyzej.
pause
exit /b 1
