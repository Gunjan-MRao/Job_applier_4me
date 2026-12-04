"""Interview prep pack: made when you mark a job "Got an interview"."""
from __future__ import annotations

from .prepare import ask_ai, drafter_order
from .review import advert_text, facts_for

PREP_TASK = """The candidate has an interview for the job in ADVERT. Write their prep notes, using ONLY the FACTS about them
(never invent experience, numbers, tools or certificates). British English, plain words, no semicolons.
Use exactly these headings:

THE ROLE IN ONE LINE
WHAT THEY CARE ABOUT MOST: the 4 or 5 things the advert stresses
LIKELY QUESTIONS AND HOW TO ANSWER: 8 questions. For each, a short answer plan built from one real example
in FACTS: what was happening, what they did, and the result with the real number. Keep each plan to 3 or 4 lines.
HARD QUESTIONS: 3 questions about their gaps (from the advert) and an honest, positive way to answer each
VISA AND SALARY: how to explain their visa position and sponsorship need simply and confidently, and a salary answer
that fits the advert and their target
QUESTIONS TO ASK THEM: 5 good questions
ON THE DAY: 3 practical reminders
"""


def make(job: dict, profile: str, settings: dict) -> str:
    text, who = ask_ai(PREP_TASK, facts_for(profile), advert_text(job), drafter_order(settings), timeout=600)
    return f"{text}\n\n(written by {who})"
