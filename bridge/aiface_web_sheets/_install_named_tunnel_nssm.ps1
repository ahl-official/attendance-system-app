#Requires -RunAsAdministrator
$ErrorActionPreference = "Continue"
$log = "C:\Users\HP\Desktop\attendance system app\attendance-app\bridge\aiface_web_sheets\_named_tunnel_nssm.log"
function L($m) { Add-Content $log $m; Write-Host $m }
Remove-Item $log -ErrorAction SilentlyContinue
L ("=== nssm install " + (Get-Date -Format o))

$nssm = "C:\Users\HP\Desktop\attendance system app\attendance-app\bridge\aiface_web_sheets\nssm\nssm.exe"
$cf = "C:\cloudflared\cloudflared.exe"
$config = "C:\cloudflared\config.yml"
$svc = "CloudflaredTunnel"

# Kill all cloudflared processes (manual + stale)
Get-Process cloudflared -ErrorAction SilentlyContinue | Stop-Process -Force -ErrorAction SilentlyContinue
Start-Sleep 2

# Remove broken official agent / old services
foreach ($name in @("cloudflared","Cloudflared","CloudflaredTunnel")) {
  & $nssm stop $name 2>&1 | Out-Null
  & $nssm remove $name confirm 2>&1 | Out-Null
  sc.exe stop $name 2>&1 | Out-Null
  sc.exe delete $name 2>&1 | Out-Null
  & $cf service uninstall 2>&1 | Out-Null
}
Start-Sleep 2

& $nssm install $svc $cf
& $nssm set $svc AppParameters "--config `"$config`" tunnel run"
& $nssm set $svc AppDirectory "C:\cloudflared"
& $nssm set $svc DisplayName "Cloudflared Named Tunnel (salon-scanner)"
& $nssm set $svc Description "Permanent tunnel scanner.hairscalptradingco.com -> 192.168.1.200:80"
& $nssm set $svc Start SERVICE_AUTO_START
& $nssm set $svc AppStdout "C:\cloudflared\tunnel.out.log"
& $nssm set $svc AppStderr "C:\cloudflared\tunnel.err.log"
& $nssm set $svc AppRotateFiles 1
& $nssm set $svc AppRotateBytes 1048576
& $nssm set $svc AppExit Default Restart
& $nssm set $svc AppRestartDelay 5000
& $nssm start $svc
Start-Sleep 8

sc.exe query $svc | ForEach-Object { L "$_" }
sc.exe qc $svc | ForEach-Object { L "$_" }
Get-CimInstance Win32_Process -Filter "name='cloudflared.exe'" | ForEach-Object { L ("PROC " + $_.CommandLine) }
Get-Content "C:\cloudflared\tunnel.err.log" -Tail 25 -ErrorAction SilentlyContinue | ForEach-Object { L "ERR $_" }

$code = curl.exe -s -o NUL -w "%{http_code}" --max-time 25 "https://scanner.hairscalptradingco.com/logview.html"
L "public_http=$code"
& $cf tunnel info salon-scanner 2>&1 | ForEach-Object { L "$_" }
L "=== NSSM_DONE ==="
