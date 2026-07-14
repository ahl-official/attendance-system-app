import os
import paramiko

c = paramiko.SSHClient()
c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
c.connect("103.204.169.245", username="root", password=os.environ["VPS_PASS"], timeout=20)
cmd = r"""
set -e
echo '=== sites-enabled ==='
ls -la /etc/nginx/sites-enabled/
echo '=== grep ==='
grep -RIn 'sslip\|listen 443\|Permissions-Policy\|add_header\|server_name\|proxy_pass' /etc/nginx/sites-enabled/ /etc/nginx/conf.d/ 2>/dev/null | head -80
echo '=== sslip conf ==='
for f in /etc/nginx/sites-enabled/* /etc/nginx/sites-available/*; do
  case "$f" in *sslip*| *salary*| *8002*) echo "---- $f"; sed -n '1,160p' "$f";; esac
done
"""
_, o, e = c.exec_command(cmd, timeout=30)
print(o.read().decode("utf-8", "replace"))
print(e.read().decode("utf-8", "replace"))
c.close()
