@echo off
rem Starts a ClicPy preset-buttons window without a console window.
rem   presets.bat                  uses presets.json (created from
rem                                examples\presets_series.json the first time)
rem   presets.bat my_values.json   uses another file
rem   presets.bat debug [file]     starts with a console, to see errors
cd /d "%~dp0"
set "PYW=pythonw"
set "PY=python"
if exist ".venv\Scripts\pythonw.exe" (
    set "PYW=.venv\Scripts\pythonw.exe"
    set "PY=.venv\Scripts\python.exe"
)
set "FILE=%~1"
if /i "%~1"=="debug" set "FILE=%~2"
if "%FILE%"=="" (
    if not exist "presets.json" copy /y "examples\presets_series.json" "presets.json" >nul
    set "FILE=presets.json"
)
if /i "%~1"=="debug" (
    "%PY%" -m clicpy presets "%FILE%"
    pause
    exit /b
)
start "" "%PYW%" -m clicpy presets "%FILE%"
