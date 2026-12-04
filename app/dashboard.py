"""Numbers for the Dashboard tab, worked out from the job list."""
from __future__ import annotations

import re
from datetime import date, datetime, timedelta
from pathlib import Path

MONTHS = {m: i for i, m in enumerate(["january", "february", "march", "april", "may", "june", "july", "august",
                                      "september", "october", "november", "december"], 1)}


def parse_closing(text: str) -> date | None:
    t = (text or "").strip().lower()
    m = re.match(r"(\d{1,2})/(\d{1,2})/(\d{4})", t)
    if m:
        try:
            return date(int(m.group(3)), int(m.group(2)), int(m.group(1)))
        except ValueError:
            return None
    m = re.match(r"(\d{1,2})\s+([a-z]+)\s+(\d{4})", t)
    if m and m.group(2) in MONTHS:
        try:
            return date(int(m.group(3)), MONTHS[m.group(2)], int(m.group(1)))
        except ValueError:
            return None
    m = re.match(r"(\d{4})-(\d{2})-(\d{2})", t)
    if m:
        return date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
    return None


def verdict(ai_read: str) -> str | None:
    m = re.search(r"VERDICT:\s*\**\s*(Apply|Maybe|Skip)", ai_read or "", re.I)
    return m.group(1).capitalize() if m else None


def build(con, profile: str, show_min: int = 40, follow_days: int = 9) -> dict:
    rows = [dict(r) for r in con.execute("SELECT * FROM jobs WHERE profile=?", (profile,))]
    today = date.today()
    st = lambda *s: [r for r in rows if r["status"] in s]

    shown = [r for r in st("new", "ftc") if (r["score"] or 0) >= show_min]
    applied = st("applied", "interview", "rejected")
    prepared = [r for r in rows if r.get("folder")]

    funnel = [
        ["Jobs found", sum(1 for r in rows if r.get("origin") != "tracker") + sum(1 for r in rows if r.get("origin") == "tracker")],
        ["Worth a look", len(shown) + len(applied) + len(st("later", "preparing", "ready"))],
        ["Prepared", len(prepared)],
        ["Applied", len(applied)],
        ["Interviews", len(st("interview"))],
    ]

    # applications per week, last 8 weeks (weeks start Monday)
    start = today - timedelta(days=today.weekday())
    weeks = []
    for i in range(7, -1, -1):
        ws = start - timedelta(weeks=i)
        we = ws + timedelta(days=7)
        n = sum(1 for r in applied if len(r.get("applied_on") or "") == 10
                and ws.isoformat() <= r["applied_on"] < we.isoformat())
        weeks.append([ws.strftime("%d %b"), n])

    this_week = weeks[-1][1]

    # applications per month, all history (the tracker only knows the month for older ones)
    by_month: dict[str, int] = {}
    for r in applied + st("skipped"):
        if r.get("status") == "skipped" and r.get("origin") != "tracker":
            continue
        m = (r.get("applied_on") or "")[:7]
        if re.fullmatch(r"\d{4}-\d{2}", m) and r["status"] != "skipped":
            by_month[m] = by_month.get(m, 0) + 1
    months = [[datetime.strptime(m, "%Y-%m").strftime("%b %Y"), n] for m, n in sorted(by_month.items())]

    outcomes = {"Waiting to hear": len(st("applied")), "Interview or assessment": len(st("interview")),
                "Rejected or closed": len(st("rejected"))}
    channels: dict[str, int] = {}
    for r in applied:
        c = (r.get("channel") or r.get("source") or "").strip()
        c = re.sub(r"\s*\(.*?\)", "", c)
        c = {"Totaljobs / CW Jobs": "CWJobs / Totaljobs", "Indeed Easily Apply": "Indeed Easy Apply",
             "NHS Jobs / Trac": "NHS Jobs", "NHS Jobs → Trac": "NHS Jobs", "NHS Jobs → ATS": "NHS Jobs"}.get(c, c)
        if c:
            channels[c] = channels.get(c, 0) + 1
    channels = dict(sorted(channels.items(), key=lambda x: -x[1])[:8])
    decided = len(st("rejected")) + len(st("interview"))
    reply_rate = round(100 * len(st("interview")) / decided) if decided else 0

    follow = []
    for r in st("applied"):
        if len(r.get("applied_on") or "") == 10 and r.get("origin") != "tracker":
            days = (today - date.fromisoformat(r["applied_on"][:10])).days
            if days >= follow_days:
                follow.append({"title": r["title"], "company": r["company"], "days": days, "key": r["key"]})
    follow.sort(key=lambda x: -x["days"])

    closing = []
    for r in shown + st("later", "preparing", "ready"):
        d = parse_closing(r.get("closing"))
        if d and 0 <= (d - today).days <= 10:
            closing.append({"title": r["title"], "company": r["company"], "days": (d - today).days,
                            "score": r["score"], "status": r["status"], "key": r["key"]})
    closing.sort(key=lambda x: (x["days"], -x["score"]))

    verdicts = {"Apply": 0, "Maybe": 0, "Skip": 0}
    for r in rows:
        v = verdict(r.get("ai_read"))
        if v:
            verdicts[v] += 1

    sponsor = {"Licensed sponsor": 0, "Probably a sponsor": 0, "Not confirmed": 0}
    for r in shown:
        k = {"yes": "Licensed sponsor", "likely": "Probably a sponsor"}.get(r.get("sponsor"), "Not confirmed")
        sponsor[k] += 1

    sources: dict[str, int] = {}
    for r in shown:
        sources[r["source"]] = sources.get(r["source"], 0) + 1

    pay = {"Under £35k": 0, "£35k to £42k": 0, "£42k to £50k": 0, "£50k+": 0, "Not given": 0}
    for r in shown:
        v = r.get("salary_max") or r.get("salary_min")
        if not v or v < 10000:
            pay["Not given"] += 1
        elif v < 35000:
            pay["Under £35k"] += 1
        elif v < 42000:
            pay["£35k to £42k"] += 1
        elif v < 50000:
            pay["£42k to £50k"] += 1
        else:
            pay["£50k+"] += 1

    scans = [{"when": r["started"], "new": r["new"], "found": r["found"]}
             for r in con.execute("SELECT started, found, new FROM runs WHERE profile=? ORDER BY id DESC LIMIT 10",
                                  (profile,))]
    scans.reverse()

    top = sorted([r for r in shown if verdict(r.get("ai_read")) != "Skip"], key=lambda r: -(r["score"] or 0))[:5]
    top = [{"title": r["title"], "company": r["company"], "score": r["score"], "status": r["status"],
            "verdict": verdict(r.get("ai_read")), "key": r["key"]} for r in top]

    ranked = sorted([r for r in shown + st("later", "ready", "preparing") if verdict(r.get("ai_read")) != "Skip"],
                    key=lambda r: -(r["score"] or 0))[:10]
    matches = []
    for r in ranked:
        cl = ""
        if r.get("folder"):
            f = Path(r["folder"]) / "cover_letter.txt"
            if f.exists():
                try:
                    cl = f.read_text(encoding="utf-8")
                except OSError:
                    cl = ""
        desc = re.sub(r"\s+", " ", r.get("description") or "").strip()
        matches.append({"title": r["title"], "company": r["company"], "location": r.get("location"),
                        "salary": r.get("salary_text"), "score": r["score"], "sponsor": r.get("sponsor"),
                        "verdict": verdict(r.get("ai_read")), "url": r.get("url") or "#", "status": r["status"],
                        "key": r["key"], "snippet": desc[:300], "cover_letter": cl})
    scored = [r["score"] or 0 for r in shown]
    avg = round(sum(scored) / len(scored), 1) if scored else 0

    from .shortlist import todays_five
    return {
        "today": todays_five(st("new", "ftc")),
        "matches": matches,
        "tiles": [
            ["Total jobs scraped", sum(1 for r in rows if r.get("origin") != "tracker")],
            ["Visa sponsors (worth a look)", sum(1 for r in shown if r.get("sponsor") == "yes")],
            ["Average match score", avg],
            ["Waiting for you", len([r for r in st("new") if (r["score"] or 0) >= show_min])],
            ["Fixed-term", len([r for r in st("ftc") if (r["score"] or 0) >= show_min])],
            ["Applied this week", this_week],
            ["Applied in total", len(applied)],
            ["Rejected or closed", len(st("rejected"))],
            ["Interviews per reply", f"{reply_rate}%"],
            ["Interviews", len(st("interview"))],
            ["Follow-ups due", len(follow)],
        ],
        "funnel": funnel, "weeks": weeks, "months": months, "outcomes": outcomes, "channels": channels, "follow": follow[:8], "closing": closing[:8],
        "verdicts": verdicts, "sponsor": sponsor, "sources": sources, "pay": pay, "scans": scans, "top": top,
    }
