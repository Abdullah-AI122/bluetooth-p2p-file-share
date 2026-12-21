@echo off
REM Double-click this file to build a fresh dist\P2PShare-Setup.exe
cd /d "%~dp0"
python setup.py
echo.
pause
