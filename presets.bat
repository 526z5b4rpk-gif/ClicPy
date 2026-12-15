@echo off
rem Starts a ClicPy preset-buttons window without a console window.
rem   presets.bat                  uses examples\presets.json
rem   presets.bat my_values.json   uses another file
rem   presets.bat debug [file]     starts with a console, to see errors
cd /d "%~dp0"
set "PYW=pythonw"
set "PY=python"
if exist ".venv\Scripts\pythonw.exe" (
    set "PYW=.venv\Scripts\pythonw.exe"
    set "PY=.venv\Scripts\python.exe"
)
if /i "%~1"=="debug" (
    if "%~2"=="" ( "%PY%" -m clicpy presets examples\presets.json ) else ( "%PY%" -m clicpy presets "%~2" )
    pause
    exit /b
)
if "%~1"=="" (
    start "" "%PYW%" -m clicpy presets examples\presets.json
) else (
    start "" "%PYW%" -m clicpy presets "%~1"
)
