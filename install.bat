@echo off
cd /d "%~dp0"
set "PY=python"
where py >nul 2>nul && set "PY=py -3"
%PY% --version >nul 2>nul
if errorlevel 1 (
  echo This needs Python 3. Get it from https://www.python.org/downloads/ and run this file again.
) else (
  %PY% build.py install
)
pause
