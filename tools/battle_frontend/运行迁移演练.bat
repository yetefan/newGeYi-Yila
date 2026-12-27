@echo off
setlocal
cd /d "%~dp0"
python -B -X utf8 rehearse.py
set result=%errorlevel%
pause
exit /b %result%
