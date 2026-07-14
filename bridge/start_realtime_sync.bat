@echo off
REM Run on salon PC (same network as scanner 192.168.5.219)
REM Keep this window open during salon hours

set DEVICE_IP=192.168.5.219
set DEVICE_PORT=4370
set POLL_SECONDS=30
set SALARYBOX_API=https://salarybox-alpha.vercel.app/api
set SCANNER_API_KEY=PASTE_YOUR_KEY_HERE

cd /d "%~dp0.."
python bridge\aiface_realtime_sync.py
pause
