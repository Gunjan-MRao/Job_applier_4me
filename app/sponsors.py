"""Sponsor finder: employers who already hold a Skilled Worker licence.

Two lists:
- Sponsors hiring now: licensed sponsors that keep showing up in your scans. Add their careers site
  so the app checks it every morning, even for jobs they don't post on job boards.
- Search the register: look up any town or name on the Home Office register, with a quick link to
  find each one's careers page.
"""
from __future__ import annotations

import csv
import re
from functools import lru_cache
from pathlib import Path
from urllib.parse import quote_plus

from .filters import norm_company
from .scan import ROOT, load_companies, load_settings

AGENCY = re.compile(r"recruit|resourc|search|talent|appointments|personnel|staffing|careers|hays|reed|"
                    r"michael page|robert (half|walters)|harnham|morgan mckinley|efinancialcareers|tenth revolution|"
                    r"nigel frank|adecco|randstad|manpower|pertemps|akkodis|tec ?partners|consultancy group", re.I)


@lru_cache(maxsize=2)
def _rows(path: str) -> list[dict]:
    out = []
    with open(path, encoding="utf-8-sig", errors="replace") as f:
        for r in csv.DictReader(f):
            keys = {k.strip().lower(): (v or "").strip() for k, v in r.items() if k}
            name = keys.get("organisation name", "")
            if name and "skilled worker" in keys.get("route", "").lower():
                out.append({"name": name, "town": keys.get("town/city", ""), "county": keys.get("county", ""),
                            "rating": keys.get("type & rating", "")})
    return out


def register_rows() -> list[dict]:
    p = load_settings().get("sponsor_register_csv") or "data/sponsor_register.csv"
    path = Path(p) if Path(p).is_absolute() else ROOT / p
    return _rows(str(path)) if path.exists() else []


def tracked_names() -> set[str]:
    return {norm_company(c.get("name", "")) for c in load_companies()}


def is_tracked(k: str, tracked: set[str]) -> bool:
    return any(t and (k == t or k.startswith(t + " ") or t.startswith(k + " ")) for t in tracked)


def careers_link(name: str) -> str:
    return "https://www.google.com/search?q=" + quote_plus(f'"{name}" careers jobs')


def hiring_now(db, profile: str, limit: int = 30) -> list[dict]:
    rows = db.con.execute(
        "SELECT company, status, title FROM jobs WHERE profile=? AND sponsor='yes' AND coalesce(origin,'') != 'tracker'",
        (profile,)).fetchall()
    tracked = tracked_names()
    by: dict[str, dict] = {}
    for r in rows:
        name = (r["company"] or "").strip()
        if not name or AGENCY.search(name):
            continue
        k = norm_company(name)
        e = by.setdefault(k, {"name": name, "jobs": 0, "applied": 0, "titles": [], "tracked": is_tracked(k, tracked),
                              "search": careers_link(name)})
        e["jobs"] += 1
        if r["status"] in ("applied", "interview", "rejected"):
            e["applied"] += 1
        if len(e["titles"]) < 3 and r["title"] not in e["titles"]:
            e["titles"].append(r["title"])
    return sorted(by.values(), key=lambda e: (-e["jobs"], e["name"]))[:limit]


def search(q: str = "", town: str = "", limit: int = 60) -> list[dict]:
    q, town = q.strip().lower(), town.strip().lower()
    if not q and not town:
        return []
    tracked = tracked_names()
    out = []
    for r in register_rows():
        if q and q not in r["name"].lower():
            continue
        if town and town not in (r["town"] + " " + r["county"]).lower():
            continue
        out.append(dict(r, tracked=is_tracked(norm_company(r["name"]), tracked), search=careers_link(r["name"])))
        if len(out) >= limit:
            break
    return out


def overview(db, profile: str, q: str = "", town: str = "", register=None) -> dict:
    return {"hiring_now": hiring_now(db, profile), "results": search(q, town),
            "register_size": len(register) if register is not None else 0}
