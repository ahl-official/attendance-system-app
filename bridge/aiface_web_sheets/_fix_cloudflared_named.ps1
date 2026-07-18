#Requires -RunAsAdministrator
$ErrorActionPreference = "Continue"
$log = "C:\Users\HP\Desktop\attendance system app\attendance-app\bridge\aiface_web_sheets\_fix_cloudflared_named.log"
function L($m){ Add-Content $log $m; Write-Host $m }
Remove-Item $log -EA SilentlyContinue
L ("=== fix " + (Get-Date -Format o))

$tid = "1a38b15d-1e6a-4dc2-a75f-6db8d94ee3c9"
$config = "C:\cloudflared\config.yml"
$cred = "C:\cloudflared\$tid.json"
$sysDir = "C:\Windows\System32\config\systemprofile\.cloudflared"
New-Item -ItemType Directory -Force -Path $sysDir | Out-Null
Copy-Item $config (Join-Path $sysDir "config.yml") -Force
Copy-Item $cred (Join-Path $sysDir "$tid.json") -Force
# Also user profile copy
$userDir = "C:\Users\HP\.cloudflared"
Copy-Item $config (Join-Path $userDir "config.yml") -Force

# Force binPath to run named tunnel with explicit config
$bin = 'C:\cloudflared\cloudflared.exe --config C:\cloudflared\config.yml tunnel run'
cmd /c "net stop cloudflared" 2>&1 | ForEach-Object { L "$_" }
Start-Sleep 3
# Kill stuck process if STOP_PENDING
Get-Process cloudflared -EA SilentlyContinue | ForEach-Object { L ("kill pid=" + $_.Id); Stop-Process -Id $_.Id -Force -EA SilentlyContinue }
Start-Sleep 2
sc.exe config cloudflared binPath= "$bin" | ForEach-Object { L "$_" }
sc.exe config cloudflared start= auto | ForEach-Object { L "$_" }
cmd /c "net start cloudflared" 2>&1 | ForEach-Object { L "$_" }
Start-Sleep 6
sc.exe query cloudflared | ForEach-Object { L "$_" }
sc.exe qc cloudflared | ForEach-Object { L "$_" }

Get-CimInstance Win32_Process -Filter "name='cloudflared.exe'" | ForEach-Object { L ("PROC " + $_.ProcessId + " " + $_.CommandLine) }

$code = curl.exe -s -o NUL -w "%{http_code}" --max-time 25 "https://scanner.hairscalptradingco.com/logview.html"
L "public_http=$code"
$code2 = curl.exe -s -o NUL -w "%{http_code}" --max-time 15 "https://scanner.hairscalptradingco.com/api"
L "public_api=$code2"

& "C:\cloudflared\cloudflared.exe" tunnel info salon-scanner 2>&1 | ForEach-Object { L "$_" }
L "=== FIX_DONE ==="
