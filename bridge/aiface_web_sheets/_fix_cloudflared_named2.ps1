#Requires -RunAsAdministrator
$log = "C:\Users\HP\Desktop\attendance system app\attendance-app\bridge\aiface_web_sheets\_fix_cloudflared_named.log"
function L($m){ Add-Content $log $m; Write-Host $m }
L ("=== retry " + (Get-Date -Format o))
Get-Process cloudflared -EA SilentlyContinue | Stop-Process -Force -EA SilentlyContinue
Start-Sleep 2
$bin = 'C:\cloudflared\cloudflared.exe --config C:\cloudflared\config.yml tunnel run'
sc.exe config cloudflared binPath= "$bin"
sc.exe start cloudflared
Start-Sleep 8
sc.exe query cloudflared | ForEach-Object { L $_ }
sc.exe qc cloudflared | ForEach-Object { L $_ }
Get-CimInstance Win32_Process -Filter "name='cloudflared.exe'" | ForEach-Object { L ("PROC " + $_.CommandLine) }
$code = curl.exe -s -o NUL -w "%{http_code}" --max-time 25 "https://scanner.hairscalptradingco.com/logview.html"
L "public_http=$code"
& C:\cloudflared\cloudflared.exe tunnel info salon-scanner 2>&1 | ForEach-Object { L "$_" }
L "=== FIX_DONE ==="
