@echo off
rem Starts the ClicPy measurement GUI without a console window.
rem Uses the .venv virtual environment if it exists.
cd /d "%~dp0"
if exist ".venv\Scripts\pythonw.exe" (
    start "" ".venv\Scripts\pythonw.exe" -m clicpy gui %*
) else (
    start "" pythonw -m clicpy gui %*
)
