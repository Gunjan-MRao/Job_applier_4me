"""Today's 5: the few jobs most worth your limited time today.

Based on what has worked for you so far: all of your assessment invites came from full applications
on employers' own sites (including graduate schemes), not from Easy Apply. So the pick favours:
the AI saying Apply, licensed sponsors, applying on the employer's own site, graduate schemes,
and a closing date coming up soon. Jobs the AI said Skip never appear.
"""
from __future__ import annotations

import re
from datetime import date

from .dashboard import parse_closing, verdict

OWN_SITE_SOURCES = {"NHS Jobs", "jobs.ac.uk", "Workday", "SmartRecruiters", "Greenhouse", "Lever", "Ashby",
                    "Amazon", "JLR", "Arbeitnow"}


def rank(j: dict, today: date | None = None) -> tuple[float, list[str]]:
    today = today or date.today()
    why, pts = [], float(j.get("score") or 0)
    v = verdict(j.get("ai_read"))
    if v == "Skip":
        return -1, []
    if v == "Apply":
        pts += 30
        why.append("AI says Apply")
    elif v == "Maybe":
        pts += 8
    if j.get("sponsor") == "yes":
        pts += 15
        why.append("licensed sponsor")
    elif j.get("sponsor") == "likely":
        pts += 7
    if j.get("source") in OWN_SITE_SOURCES or j.get("apply_type") == "account":
        pts += 10
        why.append("apply on their own site")
    if re.search(r"\bgraduate\b", (j.get("title") or "").lower()):
        pts += 10
        why.append("graduate scheme")
    d = parse_closing(j.get("closing"))
    if d:
        days = (d - today).days
        if 0 <= days <= 3:
            pts += 12
            why.append("closes today" if days == 0 else f"closes in {days} day" + ("s" if days > 1 else ""))
        elif 4 <= days <= 7:
            pts += 6
    if (j.get("status") == "ftc"):
        pts -= 5
    return pts, why


def todays_five(jobs: list[dict], n: int = 5) -> list[dict]:
    scored = []
    for j in jobs:
        if (j.get("score") or 0) < 35:
            continue
        pts, why = rank(j)
        if pts > 0:
            scored.append((pts, why, j))
    scored.sort(key=lambda x: -x[0])
    out, seen = [], set()
    for pts, why, j in scored:
        k = ((j.get("company") or "").lower(), (j.get("title") or "").lower())
        if k in seen:
            continue
        seen.add(k)
        out.append({"key": j["key"], "title": j["title"], "company": j["company"], "location": j.get("location"),
                    "salary": j.get("salary_text"), "url": j.get("url"), "status": j["status"],
                    "verdict": verdict(j.get("ai_read")), "why": why, "score": j.get("score")})
        if len(out) == n:
            break
    return out
