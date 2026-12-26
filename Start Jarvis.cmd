@echo off
rem Starts Jarvis with the project's own Python, which has the voice packages.
rem Python 3.13.0's pythonw.exe in .venv opens a console window, so this runs the original one for the same .venv.
setlocal
set "VENV_PY=%~dp0.venv\Scripts\pythonw.exe"
set "BASE="
for /f "usebackq tokens=1,* delims==" %%A in ("%~dp0.venv\pyvenv.cfg") do if /i "%%A"=="home " for /f "tokens=*" %%H in ("%%B") do set "BASE=%%H"
if defined BASE if exist "%BASE%\pythonw.exe" (
  set "__PYVENV_LAUNCHER__=%VENV_PY%"
  start "" "%BASE%\pythonw.exe" "%~dp0jarvis.py"
  exit /b
)
start "" "%VENV_PY%" "%~dp0jarvis.py"
