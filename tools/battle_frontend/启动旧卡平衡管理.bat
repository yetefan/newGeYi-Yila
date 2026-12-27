@echo off
setlocal
cd /d "%~dp0..\.."
set "PYTHONPATH=%CD%\OlivOS\plugin\data\newGeYi\card-panel-lib"
python -B -X utf8 newGeYi\cards\panel.py --manual-balance
if errorlevel 1 pause
