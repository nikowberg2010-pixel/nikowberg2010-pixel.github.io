@echo off
cd /d %~dp0
py -m pip install -r requirements.txt
start http://127.0.0.1:5006
py app.py
pause
