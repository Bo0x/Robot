@echo off
rem Double-click to chat with Sesame.
rem Change the address below if your robot uses another one
rem (192.168.4.1 when this PC is connected to the robot's own "Sesame-Controller" Wi-Fi).
set SESAME_ROBOT=sesame-robot.local

cd /d "%~dp0"
where py >nul 2>nul
if %errorlevel%==0 (
    py -3 -m sesame_brain %*
) else (
    python -m sesame_brain %*
)
pause
