"""Group the same job posted by several agencies or boards into one card.

Two adverts count as the same job when they have the same title (ignoring words like "Senior",
brackets and pay) and either the same pay band, or the same opening words in the advert, and the
same town. The best-scoring one is kept; the others are listed under "Also posted by".
"""
from __future__ import annotations

import re


def _title(t: str) -> str:
    t = (t or "").lower()
    t = re.sub(r"\(.*?\)|-\s*£.*|£\S+|\b\d+k\b", " ", t)
    t = re.sub(r"[^a-z ]+", " ", t)
    return " ".join(w for w in t.split() if w not in {"the", "a", "an", "of", "and", "uk", "job", "role", "hybrid", "remote"})


def _town(loc: str) -> str:
    m = re.match(r"[a-z]+", (loc or "").lower().replace("greater ", ""))
    return m.group(0) if m else ""


def _opening(desc: str) -> str:
    words = re.sub(r"[^a-z ]+", " ", (desc or "").lower()).split()
    return " ".join(words[5:25]) if len(words) > 30 else ""


def group(jobs: list[dict]) -> list[dict]:
    keep, by_key = [], {}
    for j in sorted(jobs, key=lambda x: -(x.get("score") or 0)):
        t, town = _title(j.get("title")), _town(j.get("location"))
        keys = []
        if j.get("salary_min"):
            keys.append(("pay", t, town, round(j["salary_min"] or 0), round(j.get("salary_max") or 0)))
        op = _opening(j.get("description"))
        if op:
            keys.append(("text", t, op))
        hit = next((by_key[k] for k in keys if k in by_key), None)
        if hit is not None and t:
            hit.setdefault("also", []).append({"company": j.get("company"), "source": j.get("source"),
                                               "url": j.get("url"), "key": j.get("key")})
            continue
        for k in keys:
            by_key[k] = j
        keep.append(j)
    # put the list back in the order it came in
    order = {id(j): i for i, j in enumerate(jobs)}
    return sorted(keep, key=lambda j: order[id(j)])
