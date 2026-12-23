@echo off
rem Installs the tool on this computer. Run it once: double-click this file.
cd /d "%~dp0"
set "PY="
for %%V in (3.14 3.13 3.12) do if not defined PY (py -%%V -c "print(1)" >nul 2>nul && set "PY=py -%%V")
if not defined PY (python -c "import sys; raise SystemExit(0 if (3, 12) <= sys.version_info[:2] <= (3, 14) else 1)" >nul 2>nul && set "PY=python")
if not defined PY (
  echo Python 3.12, 3.13 or 3.14 was not found on this computer.
  echo Install Python 3.14 from https://www.python.org/downloads/ and double-click this file again.
  echo.
  pause
  exit /b 1
)
%PY% own_page.py install
echo.
pause
