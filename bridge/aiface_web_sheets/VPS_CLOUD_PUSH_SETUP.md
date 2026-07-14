# Make scanner work with VPS (no laptop required)

## Why the laptop was needed before
Python was *pulling* logs from the scanner on WiFi (`192.168.5.229`).
A VPS on the internet cannot see that WiFi IP.

## New plan (what you bought the VPS for)
Scanner *pushes* punches over the internet to the VPS:
```
Face scan → internet → VPS (103.204.169.245:8002) → Google Sheet → App
```
Laptop can be OFF.

---

## Part A — Fix the scanner IP (one time)

On the AiFace device → Network / Ethernet:

1. Set **Static** (not DHCP)
2. Enter:
   - IP: `192.168.5.229`
   - Mask: `255.255.255.0`
   - Gateway: `192.168.5.1`
   - DNS: `192.168.5.1`
3. Save → reboot device

---

## Part B — Point scanner to your VPS (one time)

On the device → **COMM → Cloud Server** (or ADMS / Server):

| Setting | Value |
|--------|--------|
| Cloud Server / ADMS | **ON / Enable** |
| Server Address | `103.204.169.245` |
| Port | `8002` |
| HTTPS | **OFF** (use HTTP) |

Save → reboot device (or restart communication).

The device must reach the internet through the salon router (gateway `192.168.5.1`).

---

## Part C — Test

1. Do one face scan
2. Within ~1 minute check:
   - Google Sheet `attendance` / `Raw_Attendance`
   - Or app: http://103.204.169.245:8002
3. Admin → Settings → scanner status (if shown)

---

## After this works

- Local Windows task `SalaryBoxAiFaceSync` is **Disabled** — do not run bridge scripts on the laptop
- VPS keeps running forever via `salarybox-app` systemd + nginx on **8001 and 8002**
- Old PM2 `salarybox-bridge` was removed (it only returned OK and blocked real punches)

---

## If cloud menu looks different

Send a photo of the Comm / Cloud Server screen and we will match the exact fields.
