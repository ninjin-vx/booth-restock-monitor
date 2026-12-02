@echo off
cd /d "%~dp0"
where py >nul 2>&1
if errorlevel 1 (
    set "PY=python"
) else (
    set "PY=py -3"
)
%PY% -m pip install pyinstaller
if errorlevel 1 goto end
%PY% -m PyInstaller --noconfirm --clean --onefile --windowed --name BOOTHRestockMonitor --add-data "assets;assets" monitor.py
if errorlevel 1 goto end
echo Built: dist\BOOTHRestockMonitor.exe
:end
pause
