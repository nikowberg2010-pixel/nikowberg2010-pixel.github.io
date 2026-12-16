@echo off
py -m pip install -r requirements.txt
start http://127.0.0.1:5007
py app.py
pause
