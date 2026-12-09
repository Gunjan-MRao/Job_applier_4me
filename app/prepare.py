"""'Prepare' button: make a folder for the job with the advert, form answers
and (if Claude Code is installed) a draft cover letter and CV wording."""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
from datetime import date
from pathlib import Path

from .scan import ROOT, load_settings

APPLY_TASK = """You are writing a tailored CV and cover letter for the candidate in FACTS, for the job in ADVERT.
Follow every rule in FACTS: British English, plain everyday words, no semicolons, none of the banned words,
only real facts and real numbers from FACTS. Never invent a number, tool, title, qualification or certification.
If the employer is Computacenter, do not use the $9.8M figure (say "a large sum" instead).

Reply with ONE JSON object and nothing else, in exactly this shape:
{
  "cv": {
    "summary": "3 to 4 sentences. A catchy pitch for THIS role, not a repeat of the bullets. Mark 5 to 8 key words with **double asterisks**.",
    "bullets": ["exactly 8 bullets about the main role in FACTS (the person.job in the profile), strongest matches to the advert first, each with a real number where one exists, key words in **bold**, 25 to 40 words each"],
    "projects": [
      {"title": "Short project title from FACTS — e.g. MSc Dissertation", "bullet": "one sentence about it, tuned to this role"},
      {"title": "a second real project from FACTS, if there is one", "bullet": "one short sentence"}
    ],
    "skills": ["4 lines, each 'Group name: item, item, item', using the advert's own words where they are true for the candidate"]
  },
  "letter": {
    "re": "job title, and team if the advert names one",
    "paras": ["3 or 4 paragraphs, 250 to 380 words in total. Why this person, why this employer (one real detail from the advert), why now. If the advert asks for something they lack, be honest and show the nearest real experience. Do not include the greeting or sign-off."]
  },
  "gaps": ["anything essential in the advert the candidate does not have, one short line each"]
}"""

APPLY_TASK += """

Do not copy the advert's sentences. Reuse its hard keywords exactly (tools, methods, the job title,
named skills such as ServiceNow, ITIL, stakeholder management), but never copy a run of 5 or more of
its words, and never borrow its informal or unusual wording as the candidate's own. Write from the
candidate's real work instead and let the keywords fall into that.
"""

def safe(s: str, n: int = 40) -> str:
    s = re.sub(r"[^A-Za-z0-9 ]+", " ", s or "").strip()
    return re.sub(r"\s+", "-", s)[:n].strip("-") or "job"


def make_folder(job: dict, profile: str) -> Path:
    settings = load_settings()
    base = Path(settings.get("applications_folder", "applications"))
    base = base if base.is_absolute() else ROOT / base
    folder = base / profile / f"{date.today():%Y-%m-%d}_{safe(job['company'], 30)}_{safe(job['title'])}"
    folder.mkdir(parents=True, exist_ok=True)
    advert = (f"{job['title']}\n{job['company']}\n{job.get('location','')}\n"
              f"Salary: {job.get('salary_text','')}\nClosing: {job.get('closing','')}\n"
              f"Link: {job['url']}\n\n{job.get('description','')}\n")
    (folder / "advert.txt").write_text(advert, encoding="utf-8")
    pdir = ROOT / "profiles" / profile
    if (pdir / "form_answers.txt").exists():
        shutil.copy(pdir / "form_answers.txt", folder / "form_answers.txt")
    facts = (pdir / "facts.md").read_text(encoding="utf-8") if (pdir / "facts.md").exists() else ""
    (folder / "ask_claude.md").write_text(
        "Paste this into a Claude chat if the automatic draft did not run.\n\n"
        f"# TASK\n{APPLY_TASK}\n\n# FACTS\n{facts}\n\n# ADVERT\n{advert}", encoding="utf-8")
    return folder


def claude_available() -> str | None:
    exe = shutil.which("claude")
    if exe:
        return exe
    local = Path.home() / ".local" / "bin" / "claude.exe"
    return str(local) if local.exists() else None


def gemini_available() -> str | None:
    """Gemini now runs through Google's Antigravity CLI ('agy'). The old Gemini CLI
    no longer accepts personal Google sign-ins."""
    exe = shutil.which("agy")
    if exe:
        return exe
    local = Path.home() / "AppData" / "Local" / "agy" / "bin" / "agy.exe"
    return str(local) if local.exists() else None


# ---- API-based AIs (no install needed): NVIDIA's free hosted models, and Ollama running on this laptop
NVIDIA_URL = "https://integrate.api.nvidia.com/v1/chat/completions"
NVIDIA_MODELS_URL = "https://integrate.api.nvidia.com/v1/models"
# NVIDIA retires its free hosted models every few months (a retired one answers 410 Gone).
# Try these in order. If all are gone, ask NVIDIA which models are live and use one of those.
NVIDIA_MODELS = [
    "nvidia/nemotron-3.5-lightning-30b-a3b",
    "qwen/qwen3-next-80b-a3b-instruct",
    "nvidia/llama-3.1-nemotron-70b-instruct",
]
NVIDIA_DEFAULT_MODEL = NVIDIA_MODELS[0]
_nvidia_working = {"model": None, "gone": set()}
OLLAMA_URL = "http://127.0.0.1:11434"


def nvidia_available() -> bool:
    return bool(load_settings().get("nvidia_api_key"))


def ollama_model() -> str | None:
    """The Ollama model to use, if Ollama is switched on in Settings and running."""
    st = load_settings()
    if not st.get("use_ollama"):
        return None
    try:
        import requests
        tags = requests.get(OLLAMA_URL + "/api/tags", timeout=3).json().get("models", [])
    except Exception:
        return None
    names = [m.get("name", "") for m in tags]
    want = st.get("ollama_model") or ""
    if want and any(n == want or n.split(":")[0] == want for n in names):
        return want
    return names[0] if names else None


def available_drafters(order=("claude", "gemini")) -> list[str]:
    found = {"claude": claude_available(), "gemini": gemini_available(),
             "nvidia": nvidia_available(), "ollama": "ollama" in order and ollama_model()}
    return [d for d in order if found.get(d)]


def drafter_order(settings: dict) -> list[str]:
    order = list(settings.get("drafters") or ["gemini", "nvidia", "claude", "ollama"])
    if "nvidia" not in order:
        order.insert(order.index("gemini") + 1 if "gemini" in order else 0, "nvidia")
    if "ollama" not in order:
        order.append("ollama")
    return order


def _nvidia_live_models(key: str) -> list[str]:
    """Chat models NVIDIA lists as live right now, best guesses first."""
    import requests
    try:
        r = requests.get(NVIDIA_MODELS_URL, headers={"Authorization": f"Bearer {key}"}, timeout=20)
        ids = [m.get("id", "") for m in r.json().get("data", [])]
    except Exception:
        return []
    skip = ("embed", "rerank", "retriever", "guard", "safety", "vision", "-vl", "parse", "reward", "clip")
    ids = [i for i in ids if i and not any(w in i.lower() for w in skip)]
    rank = lambda i: (0 if "nemotron" in i else 1 if "instruct" in i else 2, i)
    return sorted(ids, key=rank)


def nvidia_model() -> str:
    """The NVIDIA model in use (the last one that answered), for labels."""
    return _nvidia_working["model"] or load_settings().get("nvidia_model") or NVIDIA_DEFAULT_MODEL


def _chat_nvidia(prompt: str, timeout: int) -> str:
    import requests
    st = load_settings()
    key = st["nvidia_api_key"]
    wanted = [_nvidia_working["model"], st.get("nvidia_model")] + NVIDIA_MODELS
    tried, looked_up = [], False
    queue = [m for i, m in enumerate(wanted) if m and m not in wanted[:i]]
    while queue:
        model = queue.pop(0)
        if model in tried or model in _nvidia_working["gone"]:
            continue
        tried.append(model)
        msgs = [{"role": "user", "content": prompt}]
        r = requests.post(NVIDIA_URL, headers={"Authorization": f"Bearer {key}"},
                          json={"model": model, "messages": msgs, "temperature": 0.3, "max_tokens": 2500},
                          timeout=min(timeout, 180))
        if r.status_code in (404, 410):
            # retired or unknown: remember it for this session and move on to the next model
            _nvidia_working["gone"].add(model)
            if _nvidia_working["model"] == model:
                _nvidia_working["model"] = None
            if not queue and not looked_up:
                looked_up = True
                queue = [m for m in _nvidia_live_models(key) if m not in tried][:5]
            continue
        if r.status_code == 429:
            raise RuntimeError("NVIDIA: free limit reached for now")
        r.raise_for_status()
        _nvidia_working["model"] = model
        text = r.json()["choices"][0]["message"].get("content") or ""
        return re.sub(r"<think>.*?</think>", "", text, flags=re.S).strip()
    raise RuntimeError("NVIDIA: every model tried has been retired (" + ", ".join(tried[:6]) + ")")


def _chat_ollama(prompt: str, timeout: int) -> str:
    import requests
    model = ollama_model()
    if not model:
        raise RuntimeError("Ollama is not running")
    r = requests.post(OLLAMA_URL + "/api/chat", json={"model": model, "stream": False,
                      "messages": [{"role": "user", "content": prompt}], "options": {"num_ctx": 8192}},
                      timeout=max(timeout, 600))
    r.raise_for_status()
    text = r.json().get("message", {}).get("content", "")
    return re.sub(r"<think>.*?</think>", "", text, flags=re.S).strip()


def _run(cmd: list[str], prompt: str, timeout: int, who: str) -> str:
    # run in an empty scratch folder so the AI agent can't touch the app's own files
    scratch = ROOT / "data" / "ai_scratch"
    scratch.mkdir(parents=True, exist_ok=True)
    env = dict(os.environ, NO_COLOR="1", TERM="dumb")
    r = subprocess.run(cmd, input=prompt, text=True, capture_output=True, cwd=str(scratch),
                       timeout=timeout, encoding="utf-8", errors="replace", env=env)
    out = (r.stdout or "").strip()
    if out and len(out) > 40:
        return out
    try:
        with open(ROOT / "data" / "ai_errors.log", "a", encoding="utf-8") as f:
            f.write(f"\n===== {who} exit {r.returncode}\nSTDOUT:\n{r.stdout}\nSTDERR:\n{r.stderr}\n")
    except OSError:
        pass
    lines = [l for l in (r.stderr or "").splitlines() if l.strip()
             and not re.search(r"ripgrep|256-color|visual experience|terminal", l, re.I)]
    raise RuntimeError(f"{who}: " + (" ".join(lines)[-250:] or out or f"exit code {r.returncode}"))


def ask_ai(task: str, facts: str, advert: str, order=("claude", "gemini"), timeout: int = 600) -> tuple[str, str]:
    """Try each AI in order. If one fails (e.g. usage limit hit), fall back to the next.
    Returns (text, which_ai_wrote_it)."""
    prompt = f"# TASK\n{task}\n\n# FACTS\n{facts}\n\n# ADVERT\n{advert}\n"
    errors = []
    for who in order:
        try:
            if who == "claude" and claude_available():
                return _run([claude_available(), "-p", "--output-format", "text"], prompt, timeout, "Claude"), "Claude"
            if who == "gemini" and gemini_available():
                # agy takes the prompt as an argument (Windows allows about 32,000 characters)
                short = f"# TASK\n{task}\n\n# FACTS\n{facts}\n\n# ADVERT\n{advert[:12000]}\n"
                return _run([gemini_available(), "-p", short + "\nReply with the finished text only. Do not use any tools.",
                             "--output-format", "text"], "", timeout, "Gemini"), "Gemini"
            if who == "nvidia" and nvidia_available():
                out = _chat_nvidia(prompt + "\nReply with the finished text only.", timeout)
                if len(out) > 40:
                    return out, "NVIDIA " + nvidia_model().split("/")[-1]
            if who == "ollama" and ollama_model():
                out = _chat_ollama(prompt + "\nReply with the finished text only.", timeout)
                if len(out) > 40:
                    return out, "Ollama " + (ollama_model() or "")
        except Exception as e:
            errors.append(f"{who}: {str(e)[:200]}")
    raise RuntimeError(" | ".join(errors) or "No AI is set up yet (see Settings)")


BANNED = ["delve", "testament", "beacon", "realm", "intricate", "pivotal", "showcasing",
          "underscores", "crucial", "additionally", "furthermore", "moreover", "endeavour",
          "leverage", "synergy", "facilitate", "spearheaded", "robust", "seamless",
          "passionate about", "i am excited to", "proven track record", "results-driven"]


def check_text(text: str, facts: str) -> list[str]:
    """Simple safety checks on what Claude wrote."""
    issues = []
    low = text.lower()
    if ";" in text:
        issues.append("contains a semicolon")
    for w in BANNED:
        if w in low:
            issues.append(f"uses '{w}'")
    for num in set(re.findall(r"\d[\d,.]*\+?%?", text)):
        core = num.rstrip(".,")
        if core and core not in facts and core.replace(",", "") not in facts.replace(",", ""):
            issues.append(f"number {core} is not in the fact bank (check it)")
    return issues


def _json_from(text: str) -> dict:
    t = text.strip()
    t = re.sub(r"^```(?:json)?\s*|\s*```$", "", t)
    start, end = t.find("{"), t.rfind("}")
    if start < 0 or end < 0:
        raise ValueError("the AI did not reply with JSON")
    return json.loads(t[start:end + 1])


def _valid(d: dict) -> dict:
    cv, lt = d["cv"], d["letter"]
    assert isinstance(cv["summary"], str) and cv["summary"].strip()
    assert isinstance(cv["bullets"], list) and 5 <= len(cv["bullets"]) <= 10
    assert isinstance(cv["skills"], list) and cv["skills"]
    cv.setdefault("projects", [])
    cv["projects"] = [p for p in cv["projects"] if isinstance(p, dict) and p.get("title") and p.get("bullet")]
    assert isinstance(lt["paras"], list) and 2 <= len(lt["paras"]) <= 5
    lt["re"] = lt.get("re") or ""
    d.setdefault("gaps", [])
    return d


def write_texts(folder: Path, content: dict, person: dict):
    from .docs import plain
    cv, lt = content["cv"], content["letter"]
    (folder / "cover_letter.txt").write_text(
        f"Re: {lt['re']}\n\n{lt.get('greeting') or 'Dear Hiring Manager,'}\n\n" + "\n\n".join(plain(p) for p in lt["paras"])
        + f"\n\n{lt.get('signoff') or 'Yours faithfully,'}\n{person['name']}\n", encoding="utf-8")
    lines = ["SUMMARY", plain(cv["summary"]), "", "EXPERIENCE"] + ["- " + plain(b) for b in cv["bullets"]]
    lines += ["", "PROJECTS"] + [f"- {plain(p['title'])}: {plain(p['bullet'])}" for p in cv["projects"]]
    lines += ["", "SKILLS"] + [plain(x) for x in cv["skills"]]
    if content.get("gaps"):
        lines += ["", "GAPS TO BE HONEST ABOUT (not on the CV)"] + ["- " + g for g in content["gaps"]]
    (folder / "cv_wording.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")


def render(folder: Path, profile: str) -> list[str]:
    """Build the PDFs from content.json. Used by Prepare and by the Rebuild PDFs button."""
    from . import docs
    content = json.loads((folder / "content.json").read_text(encoding="utf-8"))
    prof = json.loads((ROOT / "profiles" / profile / "profile.json").read_text(encoding="utf-8"))
    person = prof["person"]
    meta = content.get("job", {})
    write_texts(folder, content, person)
    notes = []
    if not docs.available():
        return ["PDFs not made: run Install.bat once more to add the PDF maker"]
    for old in list(folder.glob("*.pdf")):
        try:
            old.unlink()
        except OSError:
            pass
    cv_name = docs.role_file_name(person, "CV", meta.get("title", "Role"), meta.get("company", ""))
    cl_name = docs.role_file_name(person, "Cover_Letter", meta.get("title", "Role"), meta.get("company", ""))
    r1 = docs.cv_pdf(content["cv"], person, folder / cv_name)
    r2 = docs.letter_pdf(content["letter"], person, folder / cl_name)
    if r1["pages"] > 1:
        notes.append(f"CV runs to {r1['pages']} pages, shorten a bullet in content.json and press Rebuild PDFs")
    if r2["pages"] > 1:
        notes.append("Cover letter runs past one page, shorten it in content.json and press Rebuild PDFs")
    content["files"] = {"cv": cv_name, "letter": cl_name}
    (folder / "content.json").write_text(json.dumps(content, indent=2, ensure_ascii=False), encoding="utf-8")
    return notes


def draft(job: dict, profile: str, folder: Path, order=("claude", "gemini")) -> list[str]:
    from .docs import plain
    pdir = ROOT / "profiles" / profile
    facts = (pdir / "facts.md").read_text(encoding="utf-8")
    advert = (folder / "advert.txt").read_text(encoding="utf-8")
    notes = []
    from . import keywords
    kw = keywords.match(advert, keywords.facts_text(pdir))
    if kw["asked"]:
        advert += ("\n\n# ADVERT KEYWORDS (for the writer)\n"
                   f"The candidate genuinely has these, so use the advert's own wording for them where it fits: {', '.join(kw['have']) or 'none'}.\n"
                   f"The candidate does NOT have these, so never claim them: {', '.join(kw['missing']) or 'none'}.\n")
    from . import echo_check, posting_guard
    advert, guard_notes = posting_guard.clean(advert)
    notes += guard_notes
    task = APPLY_TASK + "\n" + posting_guard.UNTRUSTED_NOTE
    text, who = ask_ai(task, facts, advert, order)
    try:
        content = _valid(_json_from(text))
    except Exception as e:  # one retry, telling the AI what went wrong
        text, who = ask_ai(task + f"\n\nYour last reply could not be used ({type(e).__name__}). "
                           "Reply with the JSON object only.", facts, advert, order)
        content = _valid(_json_from(text))
    notes.append(f"written by {who}")
    if kw["asked"]:
        notes.append(f"keyword match {kw['pct']}%" + (f", missing: {', '.join(kw['missing'][:5])}" if kw["missing"] else ""))
    content["job"] = {"title": job.get("title", ""), "company": job.get("company", ""), "url": job.get("url", "")}
    (folder / "content.json").write_text(json.dumps(content, indent=2, ensure_ascii=False), encoding="utf-8")

    all_text = " ".join([content["cv"]["summary"], *content["cv"]["bullets"], *content["cv"]["skills"],
                         *[p["bullet"] for p in content["cv"]["projects"]], *content["letter"]["paras"]])
    notes += check_text(plain(all_text), facts + advert)
    original = (folder / "advert.txt").read_text(encoding="utf-8")
    notes += echo_check.notes(plain(all_text), original, job.get("title", ""))
    if "computacenter" in (job.get("company") or "").lower() and "9.8" in all_text:
        notes.append("mentions $9.8M in an application to Computacenter, remove it")
    words = sum(len(plain(p).split()) for p in content["letter"]["paras"])
    if not 220 <= words <= 420:
        notes.append(f"cover letter is {words} words (aim for 250 to 400)")
    notes += render(folder, profile)
    (folder / "CHECK_ME.txt").write_text(
        "Things to check before sending:\n" + "\n".join("- " + n for n in notes) + "\n", encoding="utf-8")
    return notes
