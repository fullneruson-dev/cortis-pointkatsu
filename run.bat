@echo off
cd /d %~dp0
if not exist .venv python -m venv .venv
call .venv\Scripts\activate
pip install -r requirements.txt >nul 2>&1
playwright install chromium >nul 2>&1
python macromill_auto.py >> logs\%date:~0,4%%date:~5,2%%date:~8,2%.log 2>&1
pause
