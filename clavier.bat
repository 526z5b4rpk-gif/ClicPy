@echo off
rem Lance le clavier numerique virtuel ClicPy sans fenetre de console.
cd /d "%~dp0"
if exist ".venv\Scripts\pythonw.exe" (
    start "" ".venv\Scripts\pythonw.exe" -m clicpy clavier
) else (
    start "" pythonw -m clicpy clavier
)
