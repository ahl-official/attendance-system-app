@echo off
REM Install elevated Startup task for scanner portproxy.
REM Requires one Administrator PowerShell/CMD run.
setlocal
set "ROOT=C:\Users\HP\Desktop\attendance system app\attendance-app\bridge\aiface_web_sheets"
set "BAT=%ROOT%\scanner_forward.bat"
set "TASK=SalaryBoxScannerPortForward"

net session >nul 2>&1
if errorlevel 1 (
  echo ERROR: Run this installer as Administrator.
  exit /b 1
)

schtasks /Delete /TN "%TASK%" /F >nul 2>&1
schtasks /Create /TN "%TASK%" /TR "\"%BAT%\"" /SC ONSTART /RU SYSTEM /RL HIGHEST /F
if errorlevel 1 (
  echo ERROR: Failed to create scheduled task.
  exit /b 1
)

call "%BAT%"
echo Installed and started %TASK%
schtasks /Query /TN "%TASK%" /V /FO LIST | findstr /I "TaskName Status Run As User Task To Run"
exit /b 0
