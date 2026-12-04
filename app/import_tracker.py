"""Bring in Gunjan's existing application tracker (the 750+ applications sent before this app).

Put the tracker's CSV at data/import/applications.csv. When the app starts it imports any rows it
hasn't seen, so jobs you already applied for never show up as new again. Columns used:
company, role, location, applied, status, channel, sponsorship, deadline, next_step, outlook.
"""
from __future__ import annotations

import csv
import json
import re
from datetime import datetime
from pathlib import Path

import hashlib

from .db import DB, now, status_for

STATUS_MAP = {
    "applied": "applied", "rejected": "rejected", "closed": "rejected", "skipped": "skipped",
    "withdrawn": "skipped", "assessment": "interview", "interview": "interview", "to apply": "later",
    "offer": "interview",
}
MONTHS = {m[:3].lower(): i for i, m in enumerate(
    ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
     "November", "December"], 1)}


def applied_date(text: str) -> str:
    """'2026-11-27' stays as is. 'Nov 2026' becomes '2026-11' (month known, day not)."""
    t = (text or "").strip()
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", t):
        return t
    m = re.fullmatch(r"([A-Za-z]{3})[a-z]*\s+(\d{4})", t)
    if m and m.group(1).lower() in MONTHS:
        return f"{m.group(2)}-{MONTHS[m.group(1).lower()]:02d}"
    return ""


def run(db: DB, profile: str, csv_path: Path, register=None) -> dict:
    if not csv_path.exists():
        return {"imported": 0, "updated": 0}
    rows = list(csv.DictReader(csv_path.open(encoding="utf-8-sig")))
    added = updated = 0
    for r in rows:
        company, role = (r.get("company") or "").strip(), (r.get("role") or "").strip()
        if not company or not role:
            continue
        status = STATUS_MAP.get((r.get("status") or "").strip().lower(), "applied")
        j = {"title": role, "company": company}
        key = db.make_key(j)
        bits = []
        if (r.get("status") or "").strip() not in ("Applied", "Rejected"):
            bits.append(r["status"].strip())
        for label, col in (("Outlook", "outlook"), ("Next", "next_step"), ("Sponsorship", "sponsorship")):
            if (r.get(col) or "").strip():
                bits.append(f"{label}: {r[col].strip()}")
        notes = " · ".join(bits)
        when = applied_date(r.get("applied", ""))
        existing = db.get(key, profile)
        if existing:
            # never overwrite something you have moved on yourself in this app
            if existing.get("origin") == "tracker":
                # a row that came from the tracker follows the tracker (new rejections, notes)
                if existing["status"] != status or (existing.get("notes") or "") != notes:
                    db.set(key, profile, status=status, applied_on=when or existing.get("applied_on"),
                           notes=notes, channel=r.get("channel", ""))
                    updated += 1
            elif existing["status"] in ("new", "ftc", "later", "blocked", "skipped"):
                db.set(key, profile, status=status, applied_on=when or existing.get("applied_on"),
                       notes=("From your tracker. " + notes).strip(), channel=r.get("channel", ""))
                updated += 1
            continue
        sponsor = register.check(company) if register is not None else "unknown"
        cols = ["key", "profile", "source", "title", "company", "location", "closing", "url", "description",
                "apply_type", "sponsor", "blockers", "score", "why", "status", "first_seen", "updated",
                "applied_on", "notes", "origin", "channel"]
        vals = [key, profile, "Your tracker", role, company, r.get("location", ""), r.get("deadline", ""), "", "",
                "unknown", sponsor, "[]", 0, json.dumps(["from your application tracker"]), status, now(), now(),
                when, notes, "tracker", r.get("channel", "")]
        db.con.execute(f"INSERT INTO jobs ({','.join(cols)}) VALUES ({','.join('?' * len(cols))})", vals)
        added += 1
    db.con.commit()
    return {"imported": added, "updated": updated, "rows": len(rows)}


def undo_wrong_profile(db: DB, owner: str) -> dict:
    """Older versions imported the tracker into whoever was the active profile, so Gunjan's
    applications could land on Bindu's list. Take tracker rows out of every other profile, and put
    jobs the tracker wrongly marked back to how the scan left them."""
    removed = db.con.execute("DELETE FROM jobs WHERE origin='tracker' AND profile != ?", (owner,)).rowcount
    rows = db.con.execute("SELECT key, profile, blockers FROM jobs WHERE profile != ? AND coalesce(origin,'') != 'tracker' "
                          "AND notes LIKE 'From your tracker.%'", (owner,)).fetchall()
    for r in rows:
        db.con.execute("UPDATE jobs SET status=?, notes='', applied_on=NULL, channel='', updated=? "
                       "WHERE key=? AND profile=?",
                       (status_for(json.loads(r["blockers"] or "[]")), now(), r["key"], r["profile"]))
    db.con.commit()
    return {"removed": removed, "restored": len(rows)}


def run_if_new(db: DB, profile: str, root: Path, register=None, log=print) -> dict | None:
    """Import once per new version of the CSV. The tracker is Gunjan's, so it always goes to the
    profile in settings "tracker_profile" (default "gunjan"), never to whoever is selected."""
    owner = profile or "gunjan"
    fixed = undo_wrong_profile(db, owner)
    if fixed["removed"] or fixed["restored"]:
        log(f"Tidied up: took {fixed['removed']} tracker rows off other profiles and reset {fixed['restored']} jobs there")
    src = root / "data" / "import" / "applications.csv"
    if not src.exists():
        return None
    # stamp by content (not file date), so copying the folder doesn't trigger a re-import
    stamp = owner + ":" + hashlib.sha1(src.read_bytes()).hexdigest()
    mark = root / "data" / "import" / ".imported"
    if mark.exists() and mark.read_text().strip() == stamp:
        return None
    res = run(db, owner, src, register)
    mark.write_text(stamp)
    log(f"Imported your application tracker into {owner}: {res['imported']} added, "
        f"{res['updated']} matched to jobs already here")
    return res
