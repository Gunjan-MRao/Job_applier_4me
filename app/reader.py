"""Background reader: works through every job worth a look and gets an AI verdict for each.

Uses only the free AIs (NVIDIA's hosted Nemotron, then Ollama on this laptop), so Gemini and
Claude allowances are left for drafting. Goes one advert at a time, best matches first, with a pause
between each so the free limits aren't hit. It stops on its own when nothing is left, and picks up
again when a scan adds new jobs.

Runs inside the app while it is open (switch it on in Settings), or on its own with Read_Adverts.bat.
"""
from __future__ import annotations

import sys
import threading
import time
from datetime import datetime

from . import prepare, review, scan
from .db import DB

FREE_AIS = ["nvidia", "ollama"]
STATUS = {"running": False, "read": 0, "left": None, "using": "", "last": "", "error": "", "since": ""}
_stop = threading.Event()
_lock = threading.Lock()


def free_ai_ready(settings: dict) -> str | None:
    for who in FREE_AIS:
        if who == "nvidia" and prepare.nvidia_available():
            return "NVIDIA"
        if who == "ollama" and settings.get("use_ollama") and prepare.ollama_model():
            return "Ollama"
    return None


def queue(db: DB, profile: str, floor: int) -> list[dict]:
    jobs = db.list(profile, "new", limit=5000, full=True) + db.list(profile, "ftc", limit=5000, full=True)
    todo = [j for j in jobs if (j["score"] or 0) >= floor and not (j.get("ai_read") or "").strip()]
    return sorted(todo, key=lambda j: -(j["score"] or 0))


def read_one(db: DB, profile: str, j: dict, settings: dict) -> str:
    # short adverts (e.g. search snippets) get the full advert first, so the verdict is fair
    if len(j.get("description") or "") < 800:
        try:
            full = scan.fetch_details(j, settings, {})
            if full and len(full) > len(j.get("description") or ""):
                j["description"] = full
                db.set(db.make_key(j), profile, description=full)
        except Exception:
            pass
    st = dict(settings, readers=FREE_AIS)
    text = review.read_advert(j, profile, st)
    db.set(db.make_key(j), profile, ai_read=text)
    return text


def loop(db: DB, profile: str, log=print, stop_when_done: bool = False):
    with _lock:
        if STATUS["running"]:
            return
        STATUS.update(running=True, read=0, error="", since=datetime.now().isoformat(timespec="minutes"))
    _stop.clear()
    try:
        while not _stop.is_set():
            settings = scan.load_settings()
            if not stop_when_done and not settings.get("background_reading"):
                break
            who = free_ai_ready(settings)
            if not who:
                STATUS.update(using="", error="No free AI ready: add an NVIDIA key or open Ollama")
                if stop_when_done:
                    log(STATUS["error"])
                    break
                _stop.wait(300)
                continue
            floor = scan.load_profile(profile).get("show_min_score", 40)
            todo = queue(db, profile, floor)
            STATUS.update(left=len(todo), using=who, error="")
            if not todo:
                if stop_when_done:
                    log("All jobs worth a look have a verdict. Done.")
                    break
                _stop.wait(600)          # nothing to do: look again in 10 minutes (a scan may add more)
                continue
            j = todo[0]
            try:
                read_one(db, profile, j, settings)
                STATUS["read"] += 1
                STATUS["last"] = f"{j['title']} at {j['company']}"
                STATUS["left"] = len(todo) - 1
                log(f"Read {STATUS['read']}: {j['title'][:60]} ({j['company'][:30]}), {STATUS['left']} left")
                pause = int(settings.get("reader_pause_seconds", 20 if who == "NVIDIA" else 5))
                _stop.wait(pause)
            except Exception as e:
                msg = str(e)
                STATUS["error"] = msg[:200]
                log(f"Couldn't read {j['title'][:50]}: {msg[:160]}")
                if "limit" in msg.lower() or "429" in msg:
                    log("Free limit reached for now. Waiting 15 minutes.")
                    _stop.wait(900)
                else:
                    # mark it so one bad advert can't block the queue
                    db.set(db.make_key(j), profile, ai_read=f"Couldn't read it this time ({msg[:120]}).")
                    _stop.wait(10)
    finally:
        STATUS["running"] = False


def start_in_background(db: DB, profile: str):
    if STATUS["running"]:
        return
    threading.Thread(target=loop, args=(db, profile), kwargs={"log": lambda m: None}, daemon=True).start()


def stop():
    _stop.set()


if __name__ == "__main__":     # Read_Adverts.bat
    settings = scan.load_settings()
    prof = settings.get("active_profile", "gunjan")
    print("Reading adverts with the free AI. Close this window to stop; it carries on where it left off next time.")
    try:
        loop(DB(scan.ROOT / "data" / "jobs.db"), prof, log=lambda m: print(time.strftime("%H:%M"), m, flush=True),
             stop_when_done=True)
    except KeyboardInterrupt:
        pass
    if "--no-pause" not in sys.argv:
        input("Press Enter to close.")
