@echo off
rem Double-click to chat with Sesame.
rem Change the address below if your robot uses another one
rem (192.168.4.1 when this PC is connected to the robot's own "Sesame-Controller" Wi-Fi).
set SESAME_ROBOT=sesame-robot.local

rem Voice input (needs requirements-voice.txt): 1 = on, 0 = off.
rem   SESAME_LISTEN: hands-free, say "Sesame, ..."    SESAME_TALK: press Enter to talk
set SESAME_LISTEN=0
set SESAME_TALK=0

rem Internet lookups (Wikipedia, weather): 1 = allowed, 0 = off.
set SESAME_INTERNET=0
rem Your town, for "what's the weather like?"
set SESAME_CITY=

rem About how old the children are (Sesame picks easier or harder words).
set SESAME_AGE=7

rem Where Sesame's voice comes from: auto (the robot if it has a speaker), robot or pc.
set SESAME_SPEAKER=auto

rem The robot's eyes and ears (camera + microphone on the robot, firmware/sesame-head):
rem auto = use them if the robot has them, none = use this PC's microphone and webcam.
rem With them, hands-free listening turns on by itself.
set SESAME_HEAD=auto
rem The HEAD_KEY from head-config.h, if you set one.
set SESAME_HEAD_KEY=

rem 1 = if the robot is switched off, wait for it (for a PC that runs Sesame Brain all day).
set SESAME_WAIT=1

cd /d "%~dp0"
where py >nul 2>nul
if %errorlevel%==0 (
    py -3 -m sesame_brain %*
) else (
    python -m sesame_brain %*
)
pause
