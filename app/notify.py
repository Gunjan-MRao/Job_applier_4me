"""Phone notifications through ntfy (free, no account): install the ntfy app on your phone,
subscribe to your topic name, and Job App sends a short note after each scan.

The topic name works like a password, so the app makes a long random one. Anyone who knows it can
read the notes, so they only hold job titles and employers, never personal details.
"""
from __future__ import annotations

import secrets

import requests

SERVER = "https://ntfy.sh"


def new_topic() -> str:
    return "jobapp-" + secrets.token_hex(6)


def send(settings: dict, title: str, message: str, tags: str = "briefcase", click: str = "") -> bool:
    topic = (settings.get("ntfy_topic") or "").strip()
    if not topic or not settings.get("ntfy_on", True):
        return False
    headers = {"Title": title.encode("utf-8"), "Tags": tags}
    if click:
        headers["Click"] = click
    try:
        r = requests.post(f"{SERVER}/{topic}", data=message.encode("utf-8"), headers=headers, timeout=15)
        return r.ok
    except Exception:
        return False


def scan_summary(settings: dict, db, profile: str, result: dict, phone_url: str = "") -> bool:
    from . import dashboard
    d = dashboard.build(db.con, profile)
    today = d.get("today", [])
    lines = []
    if result:
        lines.append(f"{result.get('new', 0)} new jobs, {result.get('good', 0)} worth a look.")
    if today:
        lines.append("Today's picks:")
        for t in today[:5]:
            tag = f" ({', '.join(t['why'][:2])})" if t.get("why") else ""
            lines.append(f"• {t['title']} at {t['company']}{tag}")
    closing = [c for c in d.get("closing", []) if c["days"] <= 2]
    if closing:
        lines.append(f"Closing within 2 days: {len(closing)}")
    if d.get("follow"):
        lines.append(f"Follow-ups due: {len(d['follow'])}")
    return send(settings, "Job App: morning list", "\n".join(lines) or "Scan finished.", click=phone_url)
