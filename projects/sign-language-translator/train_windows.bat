@echo off
cd /d %~dp0
echo Installing training tools. This can take a few minutes first time.
py -m pip install flask opencv-python mediapipe scikit-learn numpy
echo.
echo Collect samples one label at a time.
echo For each label: hold the sign, press SPACE many times from different angles, Q to finish that label.
echo Aim for at least 50 samples per label. More labels and more variety makes it better.
echo.
:loop
set /p LABEL=Type a label like A or HELLO, or type DONE to train: 
if /i "%LABEL%"=="DONE" goto train
if "%LABEL%"=="" goto loop
py collect_samples.py %LABEL%
goto loop
:train
echo Training model from samples.csv ...
py train_model.py samples.csv random_forest
echo.
echo Done. If model.pkl was saved, start run_windows.bat, open the app, tick Use my trained model.
pause
