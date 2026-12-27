@echo off
setlocal
cd /d "%~dp0"
python -B -X utf8 lobby.py --archive
if errorlevel 1 pause
