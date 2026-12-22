@echo off
cd /d %~dp0
py -3 -m venv .venv 2>nul || python -m venv .venv
call .venv\Scripts\activate.bat
python -m pip install -r requirements.txt
start http://127.0.0.1:5013
python app.py
pause
