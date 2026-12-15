@echo off
rem Lance le clavier numerique virtuel ClicPy sans fenetre de console.
rem   clavier.bat         lancement normal (ou ramene le clavier deja ouvert)
rem   clavier.bat reset   replace le clavier en bas a droite de l'ecran
rem   clavier.bat debug   lancement avec console, pour voir les erreurs
cd /d "%~dp0"
set "PYW=pythonw"
set "PY=python"
if exist ".venv\Scripts\pythonw.exe" (
    set "PYW=.venv\Scripts\pythonw.exe"
    set "PY=.venv\Scripts\python.exe"
)
if /i "%~1"=="debug" (
    "%PY%" -m clicpy clavier
    pause
    exit /b
)
if /i "%~1"=="reset" (
    start "" "%PYW%" -m clicpy clavier --reset
    exit /b
)
start "" "%PYW%" -m clicpy clavier
