@echo off
cd /d "%~dp0"
echo Start VOICEVOX before running this script.
where py >nul 2>&1
if not errorlevel 1 (
    py -3 monitor.py --prepare-voice
) else (
    python monitor.py --prepare-voice
)
pause
