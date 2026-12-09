"""Ask Gemini (or Claude) to read an advert and give a short verdict for this person."""
from __future__ import annotations

from pathlib import Path

from . import posting_guard
from .prepare import ask_ai, available_drafters

ROOT = Path(__file__).resolve().parent.parent

READ_TASK = """You are helping a UK job seeker decide quickly whether an advert is worth applying for.
Use only the FACTS about the person (including the visa rules at the end) and the ADVERT. Do not invent
anything about the company or the job. If the advert does not say something, write "not stated".
Write in plain British English. No semicolons. Keep it under 220 words. Use exactly these headings,
each followed by one or two short lines:

VERDICT: Apply / Maybe / Skip, plus one line on why
WHAT THE JOB IS: what they would actually do day to day
FIT: which of the candidate's skills and experience match
GAPS: what they ask for that the candidate does not have, and whether it is a must-have
VISA: is the salary above the threshold that applies to the candidate (new entrant or general), is the role likely
graduate level, any wording about sponsorship or right to work, and could their partner work as a dependant
LOCATION: where, how many office days, and any travel (the candidate will relocate anywhere in the UK)
SALARY: the figure, and whether it meets their target
RED FLAGS: security clearance, residency years, fixed term, agency with no client named, or anything odd
FOR THE APPLICATION: two things from their background to lead with for this role
"""
READ_TASK += "\n" + posting_guard.UNTRUSTED_NOTE + "\n"


def reader_order(settings: dict) -> list[str]:
    order = settings.get("readers") or ["nvidia", "gemini", "ollama"]
    for extra in ("nvidia", "ollama"):          # new AIs join the queue even on older settings files
        if extra not in order:
            order = ([extra] + order) if extra == "nvidia" else (order + [extra])
    return order


def can_read(settings: dict) -> bool:
    return bool(available_drafters(reader_order(settings)))


def facts_for(profile: str) -> str:
    pdir = ROOT / "profiles" / profile
    facts = (pdir / "facts.md").read_text(encoding="utf-8") if (pdir / "facts.md").exists() else ""
    import json
    pj = pdir / "profile.json"
    if pj.exists():
        prof = json.loads(pj.read_text(encoding="utf-8"))
        facts += ("\n\n# HIS JOB SEARCH TARGETS\n"
                  f"- Lowest salary they will consider: £{prof.get('salary_floor', 0):,}\n"
                  f"- Target salary: £{prof.get('salary_target', 0):,}\n"
                  "- Lives in Coventry. Happy to relocate anywhere in the UK for the right role, so a far-away "
                  "location is NOT a reason to skip. Mention the commute or relocation only as a note.\n"
                  "- Open to fixed-term contracts as well as permanent roles.\n")
    rules = ROOT / "profiles" / "visa_rules.md"
    if rules.exists():
        facts += "\n\n" + rules.read_text(encoding="utf-8")
    return facts


def advert_text(job: dict) -> str:
    return (f"Title: {job.get('title')}\nEmployer: {job.get('company')}\nLocation: {job.get('location')}\n"
            f"Salary: {job.get('salary_text') or ''}\nContract: {job.get('contract') or ''}\n"
            f"Closing: {job.get('closing') or ''}\nOn the sponsor register: {job.get('sponsor')}\n\n"
            f"{job.get('description') or ''}")


def read_advert(job: dict, profile: str, settings: dict) -> str:
    advert, warnings = posting_guard.clean(advert_text(job))
    text, who = ask_ai(READ_TASK, facts_for(profile), advert, reader_order(settings), timeout=240)
    extra = ("\n\nWARNING: " + "\nWARNING: ".join(warnings)) if warnings else ""
    return f"{text}{extra}\n\n(read by {who})"
