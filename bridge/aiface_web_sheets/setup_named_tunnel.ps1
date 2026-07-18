#Requires -RunAsAdministrator
<#
  Named Cloudflare Tunnel setup for scanner.hairscalptradingco.com
  Run AFTER cloudflared tunnel login succeeds (cert.pem exists).

  Usage (Admin PowerShell):
    powershell -ExecutionPolicy Bypass -File "C:\Users\HP\Desktop\attendance system app\attendance-app\bridge\aiface_web_sheets\setup_named_tunnel.ps1"
#>
$ErrorActionPreference = "Stop"
$Cloudflared = "C:\cloudflared\cloudflared.exe"
$ConfigPath = "C:\cloudflared\config.yml"
$Cert = Join-Path $env:USERPROFILE ".cloudflared\cert.pem"
$Hostname = "scanner.hairscalptradingco.com"
$TunnelName = "salon-scanner"
$Origin = "http://192.168.1.200:80"
$VpsKey = "C:\Users\HP\Desktop\attendance system app\attendance-app\bridge\aiface_web_sheets\vps_tunnel_watchdog_ed25519"
$VpsHost = "103.204.169.245"

function Write-Step($m) { Write-Host "`n=== $m ===" -ForegroundColor Cyan }

if (-not (Test-Path $Cloudflared)) { throw "Missing $Cloudflared" }
if (-not (Test-Path $Cert)) {
  throw "Missing $Cert — run: C:\cloudflared\cloudflared.exe tunnel login  (authorize hairscalptradingco.com in browser first)"
}

Write-Step "Create tunnel $TunnelName (idempotent)"
$existing = & $Cloudflared tunnel list 2>&1 | Out-String
$TunnelId = $null
if ($existing -match [regex]::Escape($TunnelName)) {
  Write-Host "Tunnel already listed:"
  Write-Host $existing
  # Parse UUID from list for this name
  $line = ($existing -split "`n") | Where-Object { $_ -match $TunnelName } | Select-Object -First 1
  if ($line -match "([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})") {
    $TunnelId = $Matches[1]
  }
}
if (-not $TunnelId) {
  $createOut = & $Cloudflared tunnel create $TunnelName 2>&1 | Out-String
  Write-Host $createOut
  if ($createOut -match "([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})") {
    $TunnelId = $Matches[1]
  }
}
if (-not $TunnelId) { throw "Could not determine tunnel ID" }
Write-Host "TUNNEL_ID=$TunnelId"

$CredFile = Join-Path $env:USERPROFILE ".cloudflared\$TunnelId.json"
# Also copy credentials next to config for LocalSystem readability
$CredCopy = "C:\cloudflared\$TunnelId.json"
if (-not (Test-Path $CredFile)) { throw "Credentials file missing: $CredFile" }
Copy-Item $CredFile $CredCopy -Force

Write-Step "Route DNS $Hostname -> $TunnelName"
& $Cloudflared tunnel route dns $TunnelName $Hostname 2>&1 | Write-Host

Write-Step "Write $ConfigPath"
@"
tunnel: $TunnelId
credentials-file: $CredCopy
ingress:
  - hostname: $Hostname
    service: $Origin
  - service: http_status:404
"@ | Set-Content -Path $ConfigPath -Encoding ASCII
Get-Content $ConfigPath

Write-Step "Reinstall cloudflared Windows service with named tunnel config"
# Stop/delete quick-tunnel service
cmd /c "net stop cloudflared" 2>$null
Start-Sleep 2
# Prefer cloudflared uninstall if present
& $Cloudflared service uninstall 2>$null
cmd /c "sc delete cloudflared" 2>$null
Start-Sleep 2

# Install with explicit config (works for LocalSystem)
& $Cloudflared --config $ConfigPath service install
if ($LASTEXITCODE -ne 0) { throw "service install failed" }

# Ensure LocalSystem can read creds + config
icacls $ConfigPath /grant "SYSTEM:(R)" | Out-Null
icacls $CredCopy /grant "SYSTEM:(R)" | Out-Null
icacls "C:\cloudflared" /grant "SYSTEM:(OI)(CI)(RX)" | Out-Null

cmd /c "net start cloudflared"
Start-Sleep 4
sc.exe query cloudflared

Write-Step "Smoke-test https://$Hostname"
Start-Sleep 3
try {
  $code = curl.exe -s -o NUL -w "%{http_code}" --max-time 20 "https://$Hostname/logview.html"
  Write-Host "HTTP $code from https://$Hostname/logview.html"
} catch {
  Write-Host "Smoke test warning: $_"
}

Write-Step "Update VPS AIFACE_BASE_URL"
if (-not (Test-Path $VpsKey)) { throw "Missing VPS SSH key $VpsKey" }
$remote = @"
set -e
ENV=/opt/salary-box-aiface-sync/.env
python3 - <<'PY'
from pathlib import Path
path = Path("/opt/salary-box-aiface-sync/.env")
url = "https://$Hostname"
lines = path.read_text(encoding="utf-8").splitlines()
out, seen = [], False
for line in lines:
    if line.startswith("AIFACE_BASE_URL="):
        out.append(f"AIFACE_BASE_URL={url}")
        seen = True
    else:
        out.append(line)
if not seen:
    out.append(f"AIFACE_BASE_URL={url}")
path.write_text("\n".join(out) + "\n", encoding="utf-8")
PY
chmod 600 /opt/salary-box-aiface-sync/.env
systemctl restart salarybox-aiface-sync
sleep 3
systemctl is-active salarybox-aiface-sync
grep -E '^(AIFACE_BASE_URL|AIFACE_IP|AIFACE_SN|POLL_INTERVAL_SECONDS)=' /opt/salary-box-aiface-sync/.env
"@
ssh -i $VpsKey -o BatchMode=yes -o StrictHostKeyChecking=accept-new "root@$VpsHost" $remote

Write-Step "Remove SalaryBoxTunnelWatchdog (URL no longer changes)"
$nssm = "C:\Users\HP\Desktop\attendance system app\attendance-app\bridge\aiface_web_sheets\nssm\nssm.exe"
if (Test-Path $nssm) {
  & $nssm stop SalaryBoxTunnelWatchdog 2>$null
  & $nssm remove SalaryBoxTunnelWatchdog confirm 2>$null
}
cmd /c "net stop SalaryBoxTunnelWatchdog" 2>$null
cmd /c "sc delete SalaryBoxTunnelWatchdog" 2>$null
Start-Sleep 2
sc.exe query SalaryBoxTunnelWatchdog 2>&1 | Write-Host

Write-Host "`nDONE" -ForegroundColor Green
Write-Host "Tunnel name : $TunnelName"
Write-Host "Tunnel ID   : $TunnelId"
Write-Host "Public URL  : https://$Hostname"
Write-Host "Config      : $ConfigPath"
Write-Host "Credentials : $CredCopy"
