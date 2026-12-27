@echo off
setlocal
cd /d "%~dp0"
python -B -X utf8 match.py --chain
if errorlevel 1 pause
