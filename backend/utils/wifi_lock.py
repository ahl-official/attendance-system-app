"""Office WiFi / public IP lock — supports static IPs, lists, and DDNS hostnames."""

import re
import socket

_IP_RE = re.compile(r"^(\d{1,3}\.){3}\d{1,3}$")


def _looks_like_ip(value: str) -> bool:
    return bool(_IP_RE.match(value.strip()))


def _resolve_host(host: str) -> set[str]:
    host = host.strip()
    if not host:
        return set()
    if _looks_like_ip(host):
        return {host}
    try:
        infos = socket.getaddrinfo(host, None, type=socket.SOCK_STREAM)
        return {info[4][0] for info in infos if info[4]}
    except OSError:
        return set()


def parse_wifi_targets(wifi_ip: str) -> list[str]:
    """Split comma/newline separated IPs or hostnames."""
    if not wifi_ip:
        return []
    parts = re.split(r"[,;\n]+", str(wifi_ip))
    return [p.strip() for p in parts if p.strip()]


def allowed_ips_for_wifi_config(wifi_ip: str) -> set[str]:
    allowed: set[str] = set()
    for target in parse_wifi_targets(wifi_ip):
        allowed.update(_resolve_host(target))
    return allowed


def is_office_ip_allowed(client_ip: str, wifi_ip: str) -> bool:
    if not client_ip or not wifi_ip:
        return False
    allowed = allowed_ips_for_wifi_config(wifi_ip)
    return client_ip in allowed


def wifi_lock_error(client_ip: str, wifi_ip: str) -> str:
    targets = parse_wifi_targets(wifi_ip)
    label = targets[0] if len(targets) == 1 else ", ".join(targets)
    if targets and not _looks_like_ip(targets[0]):
        return f"Not on office network. Your IP: {client_ip} (allowed host: {label})"
    return f"Not on office WiFi. Your IP: {client_ip} (allowed: {label})"
