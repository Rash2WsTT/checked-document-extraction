@echo off
rem Opens your own page in your browser. Keep the window open while you use the page.
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo The tool is not installed yet. Double-click install_windows.bat first.
  echo.
  pause
  exit /b 1
)
".venv\Scripts\python.exe" own_page.py start
echo.
pause
