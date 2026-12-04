"""Open Job App on your phone over your home Wi-Fi.

When switched on, the app listens on the laptop's Wi-Fi address as well as on the laptop itself.
A phone needs the 6-digit PIN once (it is remembered after that). Anything from outside your
Wi-Fi can't reach it. Only switch it on at home, because anyone on the same Wi-Fi who knows the
PIN could open it.
"""
from __future__ import annotations

import secrets
import socket


def lan_ip() -> str:
    """The laptop's address on the Wi-Fi (no data is sent anywhere)."""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("10.255.255.255", 1))
        return s.getsockname()[0]
    except Exception:
        return ""
    finally:
        s.close()


def new_pin() -> str:
    return f"{secrets.randbelow(1_000_000):06d}"


def app_url(settings: dict) -> str:
    if not settings.get("phone_access"):
        return ""
    ip = lan_ip()
    return f"http://{ip}:{settings.get('port', 8765)}/?pin={settings.get('phone_pin', '')}" if ip else ""


def is_local(addr: str) -> bool:
    return addr in ("127.0.0.1", "::1", "localhost")


def base_url(settings: dict) -> str:
    """The phone link without the PIN, safe to put in a notification."""
    ip = lan_ip() if settings.get("phone_access") else ""
    return f"http://{ip}:{settings.get('port', 8765)}/" if ip else ""
