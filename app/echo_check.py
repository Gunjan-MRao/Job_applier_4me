"""Spot phrases the drafts copied word for word from the advert. No AI, no cost.

A recruiter who sees their own sentences handed back reads the letter as generated from the
advert. Hard keywords (ServiceNow, ITIL, stakeholder management, the job title) are fine to reuse.
A run of 5 or more words lifted from the advert is not, so this lists them for CHECK_ME.txt.

Based on the "phrase lifts" rule in 10-echo-traps.md from Mads Lorentzen's ai-job-search
(MIT licence): https://github.com/MadsLorentzen/ai-job-search
"""
from __future__ import annotations

import re

MIN_WORDS = 5

# Small words that carry no content. A lifted run made mostly of these is a stock phrase, not a lift.
STOP = set("""a an and are as at be by for from has have i in is it its of on or our that the their this to
we will with you your they them my me us was were been being which who what when where how can could would
should may might all any each other such into over under than then so not no but if about across within
work working team teams closely role""".split())

WORD = re.compile(r"[a-z0-9£$%+#.&'-]+|,")
JOINERS = {",", "and", "or", "&", "/"}


def words(text: str) -> list[str]:
    """Lower-case words, with commas kept as their own token so lists keep their shape."""
    return [w.strip(".'-") for w in WORD.findall((text or "").lower().replace("’", "'")) if w.strip(".'-")]


def is_list(run: list[str]) -> bool:
    """'ITIL, incident management and stakeholder management' is a list of keywords, not a lifted sentence."""
    chunks, cur = [], []
    for w in run:
        if w in JOINERS:
            chunks.append(cur)
            cur = []
        else:
            cur.append(w)
    chunks.append(cur)
    return len(chunks) > 1 and all(len(c) <= 3 for c in chunks)


def lifts(draft: str, advert: str, min_words: int = MIN_WORDS, ignore: set[str] | None = None) -> list[str]:
    """Phrases of min_words or more that appear in both the draft and the advert, longest first.
    `ignore` is a set of lower-case phrases that may be reused (e.g. the job title)."""
    dw, aw = words(draft), words(advert)
    if len(dw) < min_words or len(aw) < min_words:
        return []
    grams = {tuple(aw[i:i + min_words]) for i in range(len(aw) - min_words + 1)}
    hits, i = [], 0
    while i <= len(dw) - min_words:
        if tuple(dw[i:i + min_words]) in grams:
            j = i + min_words           # grow the match while the advert still contains it
            while j < len(dw) and _in(aw, dw[i:j + 1]):
                j += 1
            hits.append(dw[i:j])
            i = j
        else:
            i += 1
    out, seen = [], set()
    ignore = {p.lower() for p in (ignore or set()) if p}
    for run in sorted(hits, key=len, reverse=True):
        phrase = " ".join(run).replace(" ,", ",")
        content = [w for w in run if w not in STOP and w != ","]
        if len(content) < 2 or is_list(run) or phrase in seen or any(phrase in ig or ig in phrase for ig in ignore):
            continue
        seen.add(phrase)
        out.append(phrase)
    return out


def _in(hay: list[str], needle: list[str]) -> bool:
    n = len(needle)
    return any(hay[k:k + n] == needle for k in range(len(hay) - n + 1))


def notes(draft: str, advert: str, title: str = "", limit: int = 6) -> list[str]:
    found = lifts(draft, advert, ignore={title.lower()} if title else None)
    out = [f"copied from the advert word for word, reword in your own words (keep tool names): \"{p}\""
           for p in found[:limit]]
    if len(found) > limit:
        out.append(f"...and {len(found) - limit} more phrase(s) copied from the advert")
    return out
