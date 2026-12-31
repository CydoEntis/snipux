@echo off
rem Runs the Snipux in this folder beside the one that is installed, and leaves
rem that one alone (snipux/trial.py). Quit the installed one first: the two
rem cannot both have the shortcuts.
rem
rem   tools\try.cmd         start it
rem   tools\try.cmd qt      start it with the old look, to compare
rem   tools\try.cmd stop    quit it
setlocal
cd /d "%~dp0.."
set SNIPUX_TRIAL=1
set PY=.venv\Scripts\python.exe

if "%~1"=="stop" (
  if exist %PY% %PY% -m snipux --quit
  exit /b 0
)

if not exist %PY% (
  echo Making a Python of its own in .venv, once.
  py -3 -m venv .venv 2>nul || python -m venv .venv
)
if not exist %PY% (
  echo Python was not found. Install it with: winget install Python.Python.3.12
  exit /b 1
)
echo Checking what it needs. The first time this is a big download.
%PY% -m pip install --quiet --disable-pip-version-check -r requirements.txt || exit /b 1

rem With it an export is several times faster, and a GIF or WebM can be cut.
if not exist .venv\ffmpeg\ffmpeg.exe (
  echo Fetching ffmpeg, once.
  %PY% packaging\fetch_ffmpeg.py win64 .venv\ffmpeg || echo Going on without it.
)
if exist .venv\ffmpeg\ffmpeg.exe set "PATH=%CD%\.venv\ffmpeg;%PATH%"

rem The first time, with the settings the installed one has.
if not exist "%USERPROFILE%\.config\snipux-trial" (
  mkdir "%USERPROFILE%\.config\snipux-trial"
  if exist "%USERPROFILE%\.config\snipux\config.json" copy /y "%USERPROFILE%\.config\snipux\config.json" "%USERPROFILE%\.config\snipux-trial\" >nul
)

if "%~1"=="qt" set SNIPUX_UI=qt
start "" .venv\Scripts\pythonw.exe -m snipux
echo Snipux is starting. Its icon is by the clock.
