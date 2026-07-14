@echo off
REM LAN pull → Raw_Attendance only. Mapping is triggered on the VPS.
cd /d "%~dp0"
call .venv\Scripts\activate.bat
python aiface_web_to_sheets.py --once
exit /b %ERRORLEVEL%
