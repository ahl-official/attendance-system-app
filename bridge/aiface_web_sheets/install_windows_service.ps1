# Install AiFace sync as a Windows Scheduled Task (runs at logon, restarts on failure)
$ErrorActionPreference = "Stop"
$Dir = Split-Path -Parent $MyInvocation.MyCommand.Path
$Bat = Join-Path $Dir "run_forever_service.bat"
$TaskName = "SalaryBoxAiFaceSync"

if (-not (Test-Path $Bat)) { throw "Missing $Bat" }

$Action = New-ScheduledTaskAction -Execute "cmd.exe" -Argument "/c `"$Bat`"" -WorkingDirectory $Dir
$Trigger = New-ScheduledTaskTrigger -AtLogOn
$Settings = New-ScheduledTaskSettingsSet `
  -AllowStartIfOnBatteries `
  -DontStopIfGoingOnBatteries `
  -StartWhenAvailable `
  -RestartCount 999 `
  -RestartInterval (New-TimeSpan -Minutes 1) `
  -ExecutionTimeLimit ([TimeSpan]::Zero)

Register-ScheduledTask -TaskName $TaskName -Action $Action -Trigger $Trigger -Settings $Settings -Force | Out-Null
Start-ScheduledTask -TaskName $TaskName

Write-Host "Installed and started: $TaskName"
Write-Host "Sync runs at Windows logon and restarts if it crashes."
Write-Host "This PC must stay on the salon WiFi (scanner 192.168.5.229)."
