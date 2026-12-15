@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  powershell.exe -NoProfile -ExecutionPolicy Bypass -File ".\setup.ps1"
  if errorlevel 1 goto fail
)
".venv\Scripts\python.exe" -X utf8 tools\desktop.py
if errorlevel 1 goto fail
exit /b 0
:fail
echo Check Python 3.12+, tkinter and setup.ps1.
pause
exit /b 1
