# Salary Box — VPS hosting (Vercel retired)

**Live app (HTTPS — use this for GPS punch):** https://103.204.169.245.sslip.io

**ADMS / device push (HTTP OK):** http://103.204.169.245:8002

Chrome blocks Location on plain `http://` IPs. Always open the HTTPS link for mobile punch.

## What runs where

| Piece | Location |
|--------|----------|
| React PWA + FastAPI | VPS `/opt/salary-box-app` via `salarybox-app` systemd |
| Google Sheets | Same spreadsheet (service account on VPS) |
| Face scanner ADMS | Device → `103.204.169.245:8002/iclock/...` |

## Redeploy

```powershell
cd attendance-app\frontend
npm run build
$env:VPS_PASS='your_password'
python ..\bridge\aiface_web_sheets\_vps_full_deploy.py
```

## Stop using Vercel

1. Open https://vercel.com → project `salarybox-alpha` (or similar) → **Settings → Delete**
2. Do not `git push` to trigger Vercel deploys anymore
3. Bookmark only http://103.204.169.245:8002

Optional later: put a domain (e.g. attendance.yourdomain.com) on Cloudflare/nginx pointing at `:8002`.
