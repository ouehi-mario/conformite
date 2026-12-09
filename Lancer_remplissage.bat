@echo off
cd /d "%~dp0"
if exist .venv\Scripts\python.exe (
  .venv\Scripts\python -m traca.presentation.tkinter.remplissage
) else (
  python -m traca.presentation.tkinter.remplissage
)
if errorlevel 1 pause
