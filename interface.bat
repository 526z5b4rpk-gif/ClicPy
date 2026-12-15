@echo off
rem Lance l'interface de mesure ClicPy sans fenetre de console.
rem Utilise l'environnement virtuel .venv s'il existe.
cd /d "%~dp0"
if exist ".venv\Scripts\pythonw.exe" (
    start "" ".venv\Scripts\pythonw.exe" -m clicpy gui %*
) else (
    start "" pythonw -m clicpy gui %*
)
