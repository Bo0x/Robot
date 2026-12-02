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

cd /d "%~dp0"
where py >nul 2>nul
if %errorlevel%==0 (
    py -3 -m sesame_brain %*
) else (
    python -m sesame_brain %*
)
pause
