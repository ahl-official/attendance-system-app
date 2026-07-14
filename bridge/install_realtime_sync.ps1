# Install Salon scanner LAN sync as a Windows scheduled task (fallback only).
# Primary automation is cloud push from the device — no PC required.

param(
    [string]$ApiKey = $env:SCANNER_API_KEY,
    [string]$DeviceIp = "192.168.5.219"
)

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
$Python = (Get-Command python -ErrorAction SilentlyContinue)?.Source
if (-not $Python) { $Python = (Get-Command py -ErrorAction SilentlyContinue)?.Source }

if (-not $Python) {
    Write-Host "Python not found. Install Python 3.10+ and retry."
    exit 1
}

if (-not $ApiKey) {
    $ApiKey = Read-Host "Enter SCANNER_API_KEY (from Vercel env)"
}

$EnvFile = Join-Path $PSScriptRoot ".env"
@"
SCANNER_API_KEY=$ApiKey
SALARYBOX_API=https://salarybox-alpha.vercel.app/api
DEVICE_IP=$DeviceIp
DEVICE_PORT=4370
POLL_SECONDS=30
"@ | Set-Content -Path $EnvFile -Encoding UTF8

$TaskName = "SalaryBoxScannerSync"
$Bat = Join-Path $PSScriptRoot "start_realtime_sync.bat"
$Action = New-ScheduledTaskAction -Execute $Bat -WorkingDirectory $Root
$Trigger = New-ScheduledTaskTrigger -AtLogOn
$Settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable

Register-ScheduledTask -TaskName $TaskName -Action $Action -Trigger $Trigger -Settings $Settings -Force | Out-Null

Write-Host "Installed scheduled task: $TaskName"
Write-Host "Runs at Windows login. Prefer cloud push on device if possible."
