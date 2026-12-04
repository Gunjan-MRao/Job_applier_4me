"""Hard blockers, sponsor-register check and the fit score. No AI, no cost."""
from __future__ import annotations

import csv
import re
from pathlib import Path

# ---------------------------------------------------------------- sponsor register
SUFFIXES = {
    "ltd", "limited", "plc", "llp", "llc", "inc", "uk", "the", "group", "co",
    "company", "holdings", "trading", "as", "t", "a", "incorporated", "corp",
}


def norm_company(name: str) -> str:
    s = (name or "").lower().replace("&", " and ")
    s = re.sub(r"\(.*?\)", " ", s)
    s = s.replace("united kingdom", " ").replace("nhs foundation trust", "nhs trust")
    s = re.sub(r"[^a-z0-9 ]", " ", s)
    words = [w for w in s.split() if w not in SUFFIXES]
    return " ".join(words)


# Trading names that differ from the legal name on the register (add your own)
ALIASES = {
    "standard life": "phoenix group management services",
    "secamb": "south east coast ambulance service nhs trust",
    "ukaea": "atomic energy authority",
    "jlr": "jaguar land rover",
    "bt group": "british telecommunications",
}


class SponsorRegister:
    def __init__(self, csv_path: str | Path | None):
        self.names: set[str] = set()
        self.first_words: dict[str, list[str]] = {}
        self.loaded_from = ""
        if csv_path and Path(csv_path).exists():
            self.load(Path(csv_path))

    def load(self, path: Path):
        with open(path, encoding="utf-8-sig", errors="replace", newline="") as f:
            reader = csv.reader(f)
            header = next(reader, [])
            col = 0
            for i, h in enumerate(header):
                if "organisation" in h.lower() and "name" in h.lower():
                    col = i
                    break
            for row in reader:
                if len(row) > col:
                    n = norm_company(row[col])
                    if n:
                        self.names.add(n)
        for n in self.names:
            self.first_words.setdefault(n.split()[0], []).append(n)
        self.loaded_from = path.name

    def __len__(self):
        return len(self.names)

    def check(self, company: str) -> str:
        """Return 'yes', 'likely' or 'unknown'."""
        if not self.names:
            return "unknown"
        n = norm_company(company)
        if not n:
            return "unknown"
        n = norm_company(ALIASES[n]) if n in ALIASES else n
        if n in self.names:
            return "yes"
        # Same leading words, e.g. "standard life" vs "standard life assurance"
        cands = self.first_words.get(n.split()[0], [])
        if len(n.split()) >= 2 or len(n) >= 4:
            for c in cands:
                if c.startswith(n + " ") and (len(n.split()) >= 2 or len(c.split()) <= 3):
                    return "likely"
                if n.startswith(c + " ") and len(c.split()) >= 2:
                    return "likely"
        return "unknown"


# ---------------------------------------------------------------- text checks
NO_SPONSOR = re.compile(
    r"(not (be )?(able|in a position) to (offer|provide|support) (visa |any )?sponsorship"
    r"|(visa )?sponsorship (is |will )?(not|unfortunately not|cannot be) (available|offered|provided|be offered)"
    r"|sponsorship[^.]{0,40}\b(is|are|will be|can ?not be)\s+(unfortunately\s+)?(not\s+)?(un)?(available|offered|provided|possible)\b(?<!\bis available)(?<!are available)"
    r"|(no|without) (visa )?sponsorship"
    r"|cannot (offer|provide|support) (visa )?sponsorship"
    r"|unable to (offer|provide|support) (visa )?sponsorship"
    r"|do(es)? not (offer|provide) (visa )?sponsorship"
    r"|will not require sponsorship"
    r"|must already (have|hold) (the |a |an )?([a-z]+ )?right to work"
    r"|must (have|hold) (the |a |an )?(existing|unrestricted|full and unrestricted|permanent) right to work)",
    re.I)
SPONSOR_OK = re.compile(
    r"(sponsorship (is )?available|we (can|will) (offer|provide|consider) (visa )?sponsorship"
    r"|require current skilled worker sponsorship to work in the uk are welcome"
    r"|visa sponsorship (can|may) be (offered|provided|considered))",
    re.I)
CLEARANCE = re.compile(
    r"(\b(sc|dv|nppv\d?|ctc)\b (level )?(security )?clearance|security check \(sc\)"
    r"|\b(e?dv|sc|ctc)[ -]?(security )?(cleared|clearance)\b|\bactive (sc|dv)\b"
    r"|national security vetting|developed vetting|hold (a )?british passport"
    r"|british (citizens?|nationals?) only|resident in the uk for (at least |a minimum of )?(the (last|past) )?(5|five) years"
    r"|lived (continuously )?in the uk for (the )?(previous|last|past) (5|five) years)",
    re.I)
FIXED_TERM = re.compile(
    r"(fixed[- ]term|\bftc\b|\b\d{1,2}[- ]months? (contract|ftc|fixed)|maternity (cover|leave cover)"
    r"|secondment|\btemporary\b|\btemp to perm\b|\bcontract role\b|\binterim\b|day rate|per day\b)",
    re.I)


def blockers(j: dict) -> list[str]:
    text = " ".join([j.get("title", ""), j.get("contract", ""), j.get("description", "")])
    out = []
    if NO_SPONSOR.search(text):
        out.append("No sponsorship")
    if CLEARANCE.search(text):
        out.append("Clearance / residency")
    contract = (j.get("contract") or "").lower()
    lo, hi = j.get("salary_min"), j.get("salary_max")
    day_rate = bool(lo and 100 <= lo < 2000) or bool(re.search(r"£\s?\d{3,4}\s*(-|to)?\s*(£\s?\d{3,4})?\s*(per|a|/)\s*day|\bday rate\b|\binside ir35\b|\boutside ir35\b", text, re.I))
    if "permanent" not in contract and (FIXED_TERM.search(text) or day_rate or contract in ("contract", "temporary")):
        out.append("Fixed-term / temp")
    return out


def sponsor_wording(j: dict) -> bool:
    return bool(SPONSOR_OK.search(j.get("description", "")))


# ---------------------------------------------------------------- score
def score(j: dict, profile: dict, sponsor: str) -> tuple[int, list[str]]:
    title = j.get("title", "").lower()
    text = title + " " + j.get("description", "").lower()
    why, pts = [], 0

    comp = (j.get("company") or "").lower()
    for bad in profile.get("exclude_companies", []):
        if bad.lower() in comp:
            return 0, [f"excluded employer '{bad}'"]

    for neg in profile.get("exclude_title_words", []):
        if re.search(r"\b" + re.escape(neg.lower()) + r"\b", title):
            return 0, [f"title has '{neg}'"]

    best = 0
    for kw, w in profile.get("title_keywords", {}).items():
        if kw.lower() in title:
            best = max(best, w)
    if best:
        pts += best
        why.append("title match")

    hits = [kw for kw in profile.get("skill_keywords", []) if kw.lower() in text]
    pts += min(len(hits) * 4, 20)
    if hits:
        why.append("skills: " + ", ".join(hits[:4]))

    lo, hi = j.get("salary_min"), j.get("salary_max")
    floor = profile.get("salary_floor", 0)
    ceiling = profile.get("salary_ceiling", 70000)
    if lo and 100 <= lo < 2000:            # a day rate, so a contractor role
        pass
    elif lo and lo > ceiling:
        pts -= 20
        why.append(f"pay starts above £{ceiling:,}, likely too senior")
    if re.search(r"\b(senior|lead|principal|head)\b", title):
        pts -= 10
        why.append("senior title")
    if hi and 1000 <= hi < floor:
        pts -= 15
        why.append(f"pay below £{floor:,}")
    elif lo or hi:
        pts += 8
        if (hi or lo) >= profile.get("salary_target", 0):
            pts += 4

    loc = (j.get("location", "") + " " + text[:600]).lower()
    near = [p for p in profile.get("preferred_places", []) if p.lower() in loc]
    if near:
        pts += 10
        why.append("near: " + near[0])
    elif re.search(r"\b(remote|hybrid)\b", loc):
        pts += 6
        why.append("hybrid/remote")

    if sponsor == "yes":
        pts += 15
        why.append("licensed sponsor")
    elif sponsor == "likely":
        pts += 8
        why.append("probably licensed sponsor")
    if sponsor_wording(j):
        pts += 10
        why.append("advert welcomes sponsorship")
    if j.get("apply_type") == "quick":
        pts += 3

    return max(0, min(100, pts)), why
