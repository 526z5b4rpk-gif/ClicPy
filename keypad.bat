@echo off
rem Starts the ClicPy virtual numeric keypad without a console window.
rem   keypad.bat         normal start (or brings back the keypad already open)
rem   keypad.bat reset   moves the keypad back to the bottom right of the screen
rem   keypad.bat debug   starts with a console, to see errors
cd /d "%~dp0"
set "PYW=pythonw"
set "PY=python"
if exist ".venv\Scripts\pythonw.exe" (
    set "PYW=.venv\Scripts\pythonw.exe"
    set "PY=.venv\Scripts\python.exe"
)
if /i "%~1"=="debug" (
    "%PY%" -m clicpy keypad
    pause
    exit /b
)
if /i "%~1"=="reset" (
    start "" "%PYW%" -m clicpy keypad --reset
    exit /b
)
start "" "%PYW%" -m clicpy keypad
