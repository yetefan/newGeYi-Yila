@echo off
setlocal
cd /d "%~dp0"
python -B -X utf8 paired.py
if errorlevel 1 pause
