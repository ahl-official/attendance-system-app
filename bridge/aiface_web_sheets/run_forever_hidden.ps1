# Silent forever AiFace -> Raw_Attendance. Mapping runs on VPS.
$ErrorActionPreference = 'Continue'
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
if (-not $Root) {
    $Root = 'c:\Users\HP\Desktop\attendance system app\attendance-app\bridge\aiface_web_sheets'
}
Set-Location -LiteralPath $Root
$py = Join-Path $Root '.venv\Scripts\python.exe'
$script = Join-Path $Root 'aiface_web_to_sheets.py'
$log = Join-Path $Root 'sync_log.txt'
$boot = Join-Path $Root 'sync_boot.log'

function Write-Boot([string]$msg) {
    $ts = Get-Date -Format 'yyyy-MM-dd HH:mm:ss'
    Add-Content -LiteralPath $boot -Value "$ts $msg" -ErrorAction SilentlyContinue
}

Write-Boot "start root=$Root"
if (-not (Test-Path -LiteralPath $py)) {
    Write-Boot 'missing python - exit 1'
    exit 1
}

while ($true) {
    $stamp = Get-Date -Format 'dd-MM-yyyy HH:mm:ss'
    Add-Content -LiteralPath $log -Value "===== $stamp sync start =====" -ErrorAction SilentlyContinue
    Write-Boot 'cycle start'
    $arg = '/c ""' + $py + '" "' + $script + '" >>"' + $log + '" 2>&1"'
    $p = Start-Process -FilePath 'cmd.exe' -ArgumentList $arg -WorkingDirectory $Root -WindowStyle Hidden -PassThru -Wait
    $code = 1
    if ($null -ne $p) { $code = $p.ExitCode }
    $stamp = Get-Date -Format 'dd-MM-yyyy HH:mm:ss'
    Add-Content -LiteralPath $log -Value "===== $stamp sync exited code=$code - restart in 5s =====" -ErrorAction SilentlyContinue
    Write-Boot "cycle exit=$code"
    Start-Sleep -Seconds 5
}
