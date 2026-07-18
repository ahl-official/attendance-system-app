@echo off
cd /d "C:\Users\HP\Desktop\attendance system app\attendance-app\bridge\aiface_web_sheets"
"C:\Users\HP\Desktop\attendance system app\attendance-app\bridge\aiface_web_sheets\.venv\Scripts\python.exe" "C:\Users\HP\Desktop\attendance system app\attendance-app\bridge\aiface_web_sheets\aiface_web_to_sheets.py" >> "C:\Users\HP\Desktop\attendance system app\attendance-app\bridge\aiface_web_sheets\sync_stdout.log" 2>> "C:\Users\HP\Desktop\attendance system app\attendance-app\bridge\aiface_web_sheets\sync_stderr.log"
