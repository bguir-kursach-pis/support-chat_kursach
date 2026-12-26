@echo off
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
    echo Missing Python environment. See README.md.
    pause
    exit /b 1
)
".venv\Scripts\python.exe" -m streamlit run expert.py --server.address 127.0.0.1 --server.port 8502 --browser.serverAddress 127.0.0.1 --browser.gatherUsageStats false
if errorlevel 1 pause
