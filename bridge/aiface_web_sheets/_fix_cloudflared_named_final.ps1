#Requires -RunAsAdministrator
$ErrorActionPreference = "Continue"
$log = "C:\Users\HP\Desktop\attendance system app\attendance-app\bridge\aiface_web_sheets\_fix_cloudflared_named.log"
function L($m) { Add-Content $log $m; Write-Host $m }
Remove-Item $log -ErrorAction SilentlyContinue
L ("=== final " + (Get-Date -Format o))

$tid = "1a38b15d-1e6a-4dc2-a75f-6db8d94ee3c9"
$cf = "C:\cloudflared\cloudflared.exe"
$config = "C:\cloudflared\config.yml"
$credDst = "C:\cloudflared\$tid.json"
$credSrc = "C:\Users\HP\.cloudflared\$tid.json"

Copy-Item $credSrc $credDst -Force
@"
tunnel: $tid
credentials-file: $credDst
ingress:
  - hostname: scanner.hairscalptradingco.com
    service: http://192.168.1.200:80
  - service: http_status:404
"@ | Set-Content $config -Encoding ASCII
Copy-Item $config "C:\Users\HP\.cloudflared\config.yml" -Force

icacls "C:\cloudflared" /grant "SYSTEM:(OI)(CI)(RX)" /T | Out-Null
icacls $config /grant "SYSTEM:(R)" | Out-Null
icacls $credDst /grant "SYSTEM:(R)" | Out-Null

# Stop any leftover cloudflared
Get-Process cloudflared -ErrorAction SilentlyContinue | Stop-Process -Force -ErrorAction SilentlyContinue
foreach ($name in @("cloudflared","Cloudflared","CloudflaredTunnel","Cloudflared agent")) {
  cmd /c "net stop $name" 2>&1 | ForEach-Object { L "$_" }
  & $cf service uninstall 2>&1 | Out-Null
  sc.exe delete $name 2>&1 | Out-Null
}
Start-Sleep 2

# Fresh install with config, then force correct binPath
& $cf --config $config service install 2>&1 | ForEach-Object { L "$_" }
Start-Sleep 1

# Discover installed service name
$svc = Get-Service | Where-Object { $_.Name -match 'cloudflared|Cloudflared' -or $_.DisplayName -match 'cloudflared|Cloudflared' }
$svc | ForEach-Object { L ("FOUND " + $_.Name + " " + $_.Status + " " + $_.DisplayName) }
$svcName = if ($svc) { $svc[0].Name } else { "cloudflared" }

$bin = "C:\cloudflared\cloudflared.exe --config C:\cloudflared\config.yml tunnel run"
sc.exe config $svcName binPath= "$bin" | ForEach-Object { L "$_" }
sc.exe config $svcName start= auto | ForEach-Object { L "$_" }
sc.exe start $svcName | ForEach-Object { L "$_" }
Start-Sleep 8

sc.exe query $svcName | ForEach-Object { L "$_" }
sc.exe qc $svcName | ForEach-Object { L "$_" }
Get-CimInstance Win32_Process -Filter "name='cloudflared.exe'" | ForEach-Object { L ("PROC " + $_.CommandLine) }

& $cf tunnel info salon-scanner 2>&1 | ForEach-Object { L "$_" }
$code = curl.exe -s -o NUL -w "%{http_code}" --max-time 25 "https://scanner.hairscalptradingco.com/logview.html"
L "public_http=$code"
$code2 = curl.exe -s -o NUL -w "%{http_code}" --max-time 20 "https://scanner.hairscalptradingco.com/api"
L "public_api=$code2"
L "=== FINAL_DONE svc=$svcName ==="
