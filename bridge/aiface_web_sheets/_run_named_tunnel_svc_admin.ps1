#Requires -RunAsAdministrator
$ErrorActionPreference = "Continue"
$log = "C:\Users\HP\Desktop\attendance system app\attendance-app\bridge\aiface_web_sheets\_named_tunnel_svc.log"
function L($m) { Add-Content -Path $log -Value $m; Write-Host $m }
Remove-Item $log -ErrorAction SilentlyContinue
L ("=== start " + (Get-Date -Format o) + " ===")

$cf = "C:\cloudflared\cloudflared.exe"
$config = "C:\cloudflared\config.yml"
$tid = "1a38b15d-1e6a-4dc2-a75f-6db8d94ee3c9"
$cred = "C:\cloudflared\$tid.json"
$nssm = "C:\Users\HP\Desktop\attendance system app\attendance-app\bridge\aiface_web_sheets\nssm\nssm.exe"
$key = "C:\Users\HP\Desktop\attendance system app\attendance-app\bridge\aiface_web_sheets\vps_tunnel_watchdog_ed25519"

# Remove watchdog
if (Test-Path $nssm) {
  & $nssm stop SalaryBoxTunnelWatchdog 2>&1 | ForEach-Object { L "$_" }
  & $nssm remove SalaryBoxTunnelWatchdog confirm 2>&1 | ForEach-Object { L "$_" }
}
cmd /c "net stop SalaryBoxTunnelWatchdog" 2>&1 | ForEach-Object { L "$_" }
cmd /c "sc delete SalaryBoxTunnelWatchdog" 2>&1 | ForEach-Object { L "$_" }

# Reinstall cloudflared named tunnel service
cmd /c "net stop cloudflared" 2>&1 | ForEach-Object { L "$_" }
Start-Sleep 2
& $cf service uninstall 2>&1 | ForEach-Object { L "$_" }
cmd /c "sc delete cloudflared" 2>&1 | ForEach-Object { L "$_" }
Start-Sleep 2

icacls $config /grant "SYSTEM:(R)" | Out-Null
icacls $cred /grant "SYSTEM:(R)" | Out-Null
icacls "C:\cloudflared" /grant "SYSTEM:(OI)(CI)(RX)" | Out-Null

& $cf --config $config service install 2>&1 | ForEach-Object { L "$_" }
cmd /c "net start cloudflared" 2>&1 | ForEach-Object { L "$_" }
Start-Sleep 6
sc.exe query cloudflared | ForEach-Object { L "$_" }
sc.exe qc cloudflared | ForEach-Object { L "$_" }

$code = curl.exe -s -o NUL -w "%{http_code}" --max-time 25 "https://scanner.hairscalptradingco.com/logview.html"
L "public_http=$code"

L "=== DONE tunnel_id=$tid ==="
