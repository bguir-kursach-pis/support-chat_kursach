@echo off
setlocal
cd /d "%~dp0" || exit /b 1
title Support Chat
if not exist ".venv\Scripts\python.exe" (
    echo Python environment .venv is missing. See README.md.
    pause
    exit /b 1
)
".venv\Scripts\python.exe" -X utf8 start_site.py
if errorlevel 1 pause
