@echo off
cd /d %~dp0
py -m pip install flask
py app.py
pause
