@echo off
rem Support Take-off - double-click to start. Needs Python 3.11+ and DWG TrueView or AutoCAD.
setlocal
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
    echo First run: setting up, this takes a minute...
    python -m venv .venv || goto :nopython
)

rem Install the requirements on the first run, and again whenever requirements.txt changes (after a git pull)
fc /b requirements.txt ".venv\requirements.installed" >nul 2>&1 || (
    echo Installing the requirements...
    ".venv\Scripts\python.exe" -m pip install --disable-pip-version-check -q -r requirements.txt || goto :failed
    copy /y requirements.txt ".venv\requirements.installed" >nul
)

".venv\Scripts\python.exe" -m support_takeoff %*
goto :eof

:nopython
echo Python was not found. Install Python 3.11 or newer from python.org, then run this again.
pause
goto :eof

:failed
echo Installing the requirements failed. Check the internet connection and run this again.
rmdir /s /q .venv
pause
