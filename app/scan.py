"""The morning scan. Run:  python -m app.scan   (uses no AI)."""
from __future__ import annotations

import json
import sys
import time
import traceback
from pathlib import Path

from . import sources as S
from .db import DB, now, status_for
from .filters import SponsorRegister, blockers, score

ROOT = Path(__file__).resolve().parent.parent
SETTINGS = ROOT / "settings.json"


def load_settings() -> dict:
    return json.loads(SETTINGS.read_text(encoding="utf-8"))


def save_settings(s: dict):
    SETTINGS.write_text(json.dumps(s, indent=2), encoding="utf-8")


def load_profile(name: str) -> dict:
    return json.loads((ROOT / "profiles" / name / "profile.json").read_text(encoding="utf-8"))


def load_companies() -> list[dict]:
    p = ROOT / "companies.json"
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else []


def save_companies(c: list[dict]):
    (ROOT / "companies.json").write_text(json.dumps(c, indent=2), encoding="utf-8")


_REGISTER = None


def register(settings: dict) -> SponsorRegister:
    global _REGISTER
    if _REGISTER is None:
        path = settings.get("sponsor_register_csv") or ""
        p = Path(path) if Path(path).is_absolute() else ROOT / path
        _REGISTER = SponsorRegister(p)
    return _REGISTER


def fetch_details(j: dict, settings: dict, companies_by_tenant: dict) -> str:
    if j["source"] == "Reed":
        return S.reed_details(j["source_id"], settings.get("reed_api_key", ""))
    if j["source"] == "NHS Jobs":
        return S.nhs_details(j["url"])
    if j["source"] == "jobs.ac.uk":
        return S.jobs_ac_uk_details(j["url"])
    if j["source"] == "Workday":
        tenant, path = j["source_id"].split(":", 1)
        c = companies_by_tenant.get(tenant)
        return S.workday_details(c, path) if c else ""
    return j.get("description", "")


def run(profile_name: str | None = None, log=print) -> dict:
    settings = load_settings()
    profile_name = profile_name or settings.get("active_profile", "gunjan")
    profile = load_profile(profile_name)
    db = DB(ROOT / "data" / "jobs.db")
    started = now()
    lines: list[str] = []

    def say(msg):
        lines.append(msg)
        log(msg)

    reg = register(settings)
    say(f"Scan for {profile.get('display_name', profile_name)} started {started}")
    say(f"Sponsor register: {len(reg):,} organisations ({reg.loaded_from or 'NOT LOADED'})")

    # re-check jobs already in the list with the latest rules
    changed = 0
    for st in ("new", "ftc", "blocked"):
        for j in db.list(profile_name, st, limit=5000, full=True):
            new_score, new_why = score(j, profile, j.get("sponsor") or "unknown")
            new_block = blockers(j)
            new_status = status_for(new_block)
            if new_score != j["score"] or new_block != j["blockers"] or new_status != st:
                db.set(db.make_key(j), profile_name, score=new_score, why=json.dumps(new_why),
                       blockers=json.dumps(new_block), status=new_status)
                changed += 1
    if changed:
        say(f"Re-checked earlier jobs with the latest rules: {changed} updated")

    found: list[dict] = []

    def collect(label, fn, *a, **kw):
        try:
            got = fn(*a, **kw)
            found.extend(got)
            say(f"  {label}: {len(got)}")
        except Exception as e:  # one broken source never stops the rest
            say(f"  {label}: ERROR {type(e).__name__}: {str(e)[:160]}")

    terms = profile["search_terms"]
    uk_wide = profile.get("search_whole_uk", True)
    for term in terms:
        say(f"Searching '{term}'")
        for place in profile.get("reed_locations", ["Coventry"]):
            collect(f"Reed ({place})", S.reed, term, place, settings.get("reed_api_key", ""),
                    distance=profile.get("reed_distance_miles", 50),
                    min_salary=profile.get("salary_floor", 0), max_results=100, log=say)
        if uk_wide:
            collect("Reed (whole UK)", S.reed, term, "", settings.get("reed_api_key", ""),
                    min_salary=profile.get("salary_floor", 0), max_results=100, log=say)
        if profile.get("nhs_jobs", True):
            collect("NHS Jobs (near you)", S.nhs_jobs, term, profile.get("nhs_location", "Coventry"),
                    profile.get("nhs_distance_miles", 40), pages=2)
            if uk_wide:
                collect("NHS Jobs (whole UK)", S.nhs_jobs, term, "", 0, pages=2)
        if profile.get("jobs_ac_uk", True):
            collect("jobs.ac.uk", S.jobs_ac_uk, term)
        if settings.get("adzuna_app_id") and settings.get("adzuna_app_key"):
            collect("Adzuna (whole UK)", S.adzuna, term, settings["adzuna_app_id"], settings["adzuna_app_key"],
                    min_salary=profile.get("salary_floor", 0))
        if settings.get("use_indeed"):
            if S.jobspy_available():
                collect("Indeed (whole UK)", S.indeed, term)
                time.sleep(3)          # be gentle with Indeed
            elif term == terms[0]:
                say("  Indeed is switched on but not installed yet: double-click Install_Indeed.bat")
        time.sleep(0.5)
    collect("Arbeitnow UK", S.arbeitnow_uk, " ".join(terms))

    grad = profile.get("graduate_terms", [])
    if grad:
        say("Searching graduate schemes")
        for term in grad:
            collect(f"Reed graduate '{term}'", S.reed, term, "", settings.get("reed_api_key", ""),
                    max_results=100, log=say)
            if profile.get("jobs_ac_uk", True):
                collect(f"jobs.ac.uk graduate '{term}'", S.jobs_ac_uk, term)
            if settings.get("adzuna_app_id") and settings.get("adzuna_app_key"):
                collect(f"Adzuna graduate '{term}'", S.adzuna, term, settings["adzuna_app_id"], settings["adzuna_app_key"])

    companies = [c for c in load_companies() if c.get("enabled", True)]
    by_tenant = {c["tenant"]: c for c in companies if c.get("platform") == "workday"}
    if companies:
        say(f"Checking {len(companies)} company career sites")
    joined = " ".join(terms)
    for c in companies:
        fn = S.COMPANY_FETCHERS.get(c.get("platform"))
        if not fn:
            continue
        if c["platform"] in ("workday", "smartrecruiters", "amazon"):
            for term in terms:
                collect(f"{c.get('name')} ({c['platform']}) '{term}'", fn, c, term)
        else:
            collect(f"{c.get('name')} ({c['platform']})", fn, c, joined)

    # de-duplicate within this run and against what we've already seen
    fresh, seen = [], set()
    for j in found:
        if not j.get("title") or not j.get("url"):
            continue
        k = db.make_key(j)
        if k in seen or db.get(k, profile_name):
            continue
        seen.add(k)
        if j.get("apply_type") == "unknown":
            j["apply_type"] = S.apply_type_from_url(j["url"])
        j["sponsor"] = reg.check(j["company"])
        j["score"], j["why"] = score(j, profile, j["sponsor"])
        fresh.append(j)
    say(f"Found {len(found)} listings, {len(fresh)} new to you")

    # read the full advert for the best new ones, then apply the hard blockers
    fresh.sort(key=lambda x: x["score"], reverse=True)
    limit = profile.get("details_limit", 40)
    for i, j in enumerate(fresh):
        if i < limit and j["score"] >= profile.get("min_score_for_details", 20):
            try:
                desc = fetch_details(j, settings, by_tenant)
                if desc:
                    j["description"] = desc
                time.sleep(0.4)
            except Exception as e:
                say(f"  details failed for {j['title'][:40]}: {type(e).__name__}")
            j["score"], j["why"] = score(j, profile, j["sponsor"])
        j["blockers"] = blockers(j)
        db.upsert(profile_name, j)

    good = [j for j in fresh if not j["blockers"] and j["score"] >= profile.get("show_min_score", 40)]

    # let Gemini read the best few adverts it hasn't read yet, so a verdict is waiting for you
    n_read = int(settings.get("auto_read_top", 3) or 0)
    from . import prepare as _prep
    if n_read and (_prep.nvidia_available() or (settings.get("use_ollama") and _prep.ollama_model())):
        n_read = max(n_read, int(settings.get("auto_read_top_free_ai", 15)))   # free AIs can read more
    if n_read:
        from . import review
        floor = profile.get("show_min_score", 40)
        todo = [j for j in db.list(profile_name, "new", limit=200, full=True)
                if j["score"] >= floor and not (j.get("ai_read") or "").strip()][:n_read]
        if todo and review.can_read(settings):
            say(f"Asking the AI to read {len(todo)} adverts...")
            for j in todo:
                key = db.make_key(j)
                try:
                    db.set(key, profile_name, ai_read=review.read_advert(j, profile_name, settings))
                except Exception as e:
                    say(f"  The AI couldn't read {j['title'][:40]}: {str(e)[:160]}")
                    break
        elif todo:
            say("Gemini (agy) not found, so adverts weren't read automatically")
    n_ftc = sum(1 for j in fresh if status_for(j["blockers"]) == "ftc")
    n_blk = sum(1 for j in fresh if status_for(j["blockers"]) == "blocked")
    say(f"Done. {len(good)} worth a look, {n_ftc} fixed-term, {n_blk} blocked automatically")
    db.log_run(profile_name, started, len(found), len(fresh), "\n".join(lines))
    (ROOT / "data" / "last_scan.log").write_text("\n".join(lines), encoding="utf-8")
    result = {"found": len(found), "new": len(fresh), "good": len(good)}
    try:
        from . import notify, phone
        if settings.get("ntfy_topic"):
            ok = notify.scan_summary(settings, db, profile_name, result, phone.base_url(settings))
            say("Sent the summary to your phone" if ok else "Couldn't send the phone notification")
    except Exception as e:
        say(f"Phone notification failed: {e}")
    return result


if __name__ == "__main__":
    try:
        if len(sys.argv) > 1:
            run(sys.argv[1])
        else:  # daily scan: everyone who has a profile
            for d in sorted((ROOT / "profiles").iterdir()):
                if (d / "profile.json").exists():
                    print(f"\n=== {d.name} ===")
                    run(d.name)
    except Exception:
        traceback.print_exc()
        (ROOT / "data").mkdir(exist_ok=True)
        (ROOT / "data" / "last_scan.log").write_text(traceback.format_exc(), encoding="utf-8")
        sys.exit(1)
