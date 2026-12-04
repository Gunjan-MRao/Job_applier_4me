"""One small SQLite file holds every job seen and what you decided."""
from __future__ import annotations

import json
import sqlite3
from datetime import datetime
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS jobs (
    key TEXT,
    profile TEXT,
    source TEXT, source_id TEXT, title TEXT, company TEXT, location TEXT,
    salary_min REAL, salary_max REAL, salary_text TEXT, contract TEXT,
    closing TEXT, posted TEXT, url TEXT, description TEXT, apply_type TEXT,
    sponsor TEXT, blockers TEXT, score INTEGER, why TEXT,
    status TEXT DEFAULT 'new',
    first_seen TEXT, updated TEXT, applied_on TEXT, folder TEXT, notes TEXT,
    ai_read TEXT,
    PRIMARY KEY (key, profile)
);
CREATE INDEX IF NOT EXISTS ix_status ON jobs(profile, status);
CREATE TABLE IF NOT EXISTS runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT, profile TEXT, started TEXT,
    finished TEXT, found INTEGER, new INTEGER, log TEXT
);
"""

STATUSES = ("new", "ftc", "later", "preparing", "ready", "applied", "interview", "rejected", "skipped", "blocked")
FIXED_TERM_ONLY = ["Fixed-term / temp"]


def status_for(blockers: list) -> str:
    """Fixed-term roles go to their own list. Anything with another blocker is blocked."""
    if not blockers:
        return "new"
    return "ftc" if blockers == FIXED_TERM_ONLY else "blocked"


def now() -> str:
    return datetime.now().isoformat(timespec="seconds")


class DB:
    def __init__(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.con = sqlite3.connect(str(path), check_same_thread=False, timeout=30)
        self.con.row_factory = sqlite3.Row
        self.con.executescript(SCHEMA)
        self._key_per_profile()
        cols = [r[1] for r in self.con.execute("PRAGMA table_info(jobs)")]
        for col in ("ai_read", "origin", "channel", "prep"):
            if col not in cols:
                self.con.execute(f"ALTER TABLE jobs ADD COLUMN {col} TEXT")
        self.con.commit()

    def _key_per_profile(self):
        """Older databases made the job key unique on its own, so the same job could not be saved
        for two profiles. Rebuild the table once so a job is unique per profile. Every row is kept."""
        info = list(self.con.execute("PRAGMA table_info(jobs)"))
        pk = [r[1] for r in sorted(info, key=lambda r: r[5]) if r[5]]
        if pk == ["key", "profile"]:
            return
        defs = []
        for r in info:
            d = f'"{r[1]}" {r[2] or ""}'.strip()
            if r[4] is not None:
                d += f" DEFAULT {r[4]}"
            defs.append(d)
        names = ",".join(f'"{r[1]}"' for r in info)
        self.con.executescript(f"""
            BEGIN;
            CREATE TABLE jobs_new ({", ".join(defs)}, PRIMARY KEY (key, profile));
            INSERT INTO jobs_new ({names}) SELECT {names} FROM jobs;
            DROP TABLE jobs;
            ALTER TABLE jobs_new RENAME TO jobs;
            CREATE INDEX IF NOT EXISTS ix_status ON jobs(profile, status);
            COMMIT;
        """)

    @staticmethod
    def make_key(j: dict) -> str:
        from .filters import norm_company
        t = " ".join(j["title"].lower().split())
        return f"{norm_company(j['company'])}|{t}"

    def upsert(self, profile: str, j: dict) -> bool:
        """Insert a new job. Returns True if it was new."""
        key = self.make_key(j)
        cur = self.con.execute("SELECT status FROM jobs WHERE key=? AND profile=?", (key, profile))
        if cur.fetchone():
            return False
        cols = ["key", "profile", "source", "source_id", "title", "company", "location",
                "salary_min", "salary_max", "salary_text", "contract", "closing", "posted",
                "url", "description", "apply_type", "sponsor", "blockers", "score", "why",
                "status", "first_seen", "updated"]
        vals = [key, profile] + [j.get(c) for c in cols[2:16]] + [
            j.get("sponsor"), json.dumps(j.get("blockers", [])), j.get("score", 0),
            json.dumps(j.get("why", [])), status_for(j.get("blockers") or []), now(), now()]
        self.con.execute(f"INSERT INTO jobs ({','.join(cols)}) VALUES ({','.join('?'*len(cols))})", vals)
        self.con.commit()
        return True

    def list(self, profile: str, status: str, limit: int = 1500, full: bool = False) -> list[dict]:
        order = "score DESC, first_seen DESC" if status in ("new", "ftc", "later", "blocked") else "updated DESC"
        rows = self.con.execute(
            f"SELECT * FROM jobs WHERE profile=? AND status=? ORDER BY {order} LIMIT ?",
            (profile, status, limit)).fetchall()
        out = []
        for r in rows:
            d = dict(r)
            d["blockers"] = json.loads(d["blockers"] or "[]")
            d["why"] = json.loads(d["why"] or "[]")
            if not full:
                d["description"] = (d["description"] or "")[:1500]
            out.append(d)
        return out

    def get(self, key: str, profile: str) -> dict | None:
        r = self.con.execute("SELECT * FROM jobs WHERE key=? AND profile=?", (key, profile)).fetchone()
        return dict(r) if r else None

    def set(self, key: str, profile: str, **fields):
        fields["updated"] = now()
        if fields.get("status") == "applied":
            fields.setdefault("applied_on", now()[:10])
        sets = ", ".join(f"{k}=?" for k in fields)
        self.con.execute(f"UPDATE jobs SET {sets} WHERE key=? AND profile=?",
                         list(fields.values()) + [key, profile])
        self.con.commit()

    def counts(self, profile: str) -> dict:
        rows = self.con.execute("SELECT status, COUNT(*) n FROM jobs WHERE profile=? GROUP BY status",
                                (profile,)).fetchall()
        return {r["status"]: r["n"] for r in rows}

    def follow_ups(self, profile: str, days: int = 9) -> list[dict]:
        rows = self.con.execute(
            "SELECT key,title,company,applied_on,url FROM jobs WHERE profile=? AND status='applied' "
            "AND length(applied_on) = 10 AND applied_on <= date('now', ?) AND applied_on >= date('now', '-30 days') "
            "AND coalesce(origin, '') != 'tracker' ORDER BY applied_on", (profile, f"-{days} days")).fetchall()
        return [dict(r) for r in rows]

    def log_run(self, profile, started, found, new, log):
        self.con.execute("INSERT INTO runs (profile, started, finished, found, new, log) VALUES (?,?,?,?,?,?)",
                         (profile, started, now(), found, new, log))
        self.con.commit()

    def last_run(self, profile):
        r = self.con.execute("SELECT * FROM runs WHERE profile=? ORDER BY id DESC LIMIT 1", (profile,)).fetchone()
        return dict(r) if r else None
