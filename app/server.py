"""The app: a small local web page at http://127.0.0.1:8765 . Run:  python -m app.server"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
import traceback
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from . import notify, phone, prepare, reader, scan
from .db import DB, STATUSES
from .sources import detect_platform, jobspy_available

ROOT = scan.ROOT
DB_ = DB(ROOT / "data" / "jobs.db")
STATE = {"scan_running": False, "scan_log": [], "preparing": {}}


def open_path(p: Path):
    try:
        if sys.platform.startswith("win"):
            os.startfile(str(p))  # type: ignore[attr-defined]
        elif sys.platform == "darwin":
            subprocess.Popen(["open", str(p)])
        else:
            subprocess.Popen(["xdg-open", str(p)])
    except Exception:
        pass


def start_scan(profile: str):
    if STATE["scan_running"]:
        return
    STATE["scan_running"], STATE["scan_log"] = True, []

    def work():
        try:
            scan.run(profile, log=lambda m: STATE["scan_log"].append(m))
        except Exception as e:
            STATE["scan_log"].append(f"Scan failed: {e}")
            STATE["scan_log"].append(traceback.format_exc()[-800:])
        finally:
            STATE["scan_running"] = False

    threading.Thread(target=work, daemon=True).start()


def start_prepare(key: str, profile: str):
    job = DB_.get(key, profile)
    if not job:
        return {"error": "job not found"}
    folder = prepare.make_folder(job, profile)
    DB_.set(key, profile, status="preparing", folder=str(folder))
    settings = scan.load_settings()
    order = prepare.drafter_order(settings)
    if not (settings.get("use_claude_cli", True) and prepare.available_drafters(order)):
        DB_.set(key, profile, status="ready",
                notes="Folder made. No AI found on this laptop, so paste ask_claude.md into Claude or Gemini.")
        return {"folder": str(folder), "claude": False}

    def work():
        try:
            notes = prepare.draft(job, profile, folder, order)
            DB_.set(key, profile, status="ready",
                    notes="CV and cover letter ready (" + "; ".join(notes[:5]) + "). Read CHECK_ME.txt before sending.")
        except Exception as e:
            DB_.set(key, profile, status="ready",
                    notes=f"Draft failed ({str(e)[:150]}). Paste ask_claude.md into Claude or Gemini.")
    threading.Thread(target=work, daemon=True).start()
    return {"folder": str(folder), "claude": True}


def start_prep(key: str, profile: str) -> dict:
    from . import interview
    job = DB_.get(key, profile)
    if not job:
        return {"error": "job not found"}
    settings = scan.load_settings()
    if not prepare.available_drafters(prepare.drafter_order(settings)):
        return {"error": "No AI is set up yet (see Settings)."}
    DB_.set(key, profile, prep="Writing your interview prep...")

    def work():
        try:
            DB_.set(key, profile, prep=interview.make(job, profile, settings))
        except Exception as e:
            DB_.set(key, profile, prep=f"Couldn't write the prep this time ({str(e)[:160]}).")
    threading.Thread(target=work, daemon=True).start()
    return {"ok": True}


def start_read(key: str, profile: str) -> dict:
    from . import review
    settings = scan.load_settings()
    job = DB_.get(key, profile)
    if not job:
        return {"error": "job not found"}
    if not review.can_read(settings):
        return {"error": "No AI is set up for reading adverts yet. Add an NVIDIA key or switch on Ollama in Settings, or sign in to Gemini (agy)."}
    DB_.set(key, profile, ai_read="Reading the advert...")

    def work():
        try:
            DB_.set(key, profile, ai_read=review.read_advert(job, profile, settings))
        except Exception as e:
            DB_.set(key, profile, ai_read=f"Couldn't read it this time ({str(e)[:160]}).")
    threading.Thread(target=work, daemon=True).start()
    return {"ok": True}


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _send(self, code=200, body=b"", ctype="application/json", extra=None):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Cache-Control", "no-store")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def _allowed(self) -> bool:
        """Requests from the laptop itself are always fine. A phone on the Wi-Fi needs the PIN once."""
        if phone.is_local(self.client_address[0]):
            return True
        settings = scan.load_settings()
        if not settings.get("phone_access"):
            return False
        pin = settings.get("phone_pin", "")
        q = {k: v[0] for k, v in parse_qs(urlparse(self.path).query).items()}
        cookie = self.headers.get("Cookie") or ""
        if pin and f"jobapp_pin={pin}" in cookie:
            return True
        if pin and q.get("pin") == pin:
            self._send(302, b"", "text/plain", {"Location": "/",
                       "Set-Cookie": f"jobapp_pin={pin}; Max-Age=31536000; Path=/; SameSite=Strict; HttpOnly"})
            return False
        self._send(403, ("<html><body style='font-family:sans-serif;background:#111;color:#ddd;padding:30px'>"
                         "<h3>Job App</h3><form>PIN: <input name='pin' inputmode='numeric' autofocus> "
                         "<button>Open</button></form></body></html>").encode(), "text/html; charset=utf-8")
        return False

    def _json(self, obj, code=200):
        self._send(code, json.dumps(obj, default=str).encode("utf-8"))

    def _body(self) -> dict:
        n = int(self.headers.get("Content-Length") or 0)
        return json.loads(self.rfile.read(n) or b"{}") if n else {}

    def do_GET(self):
        if not self._allowed():
            return
        u = urlparse(self.path)
        q = {k: v[0] for k, v in parse_qs(u.query).items()}
        settings = scan.load_settings()
        profile = q.get("profile") or settings.get("active_profile", "gunjan")
        try:
            if u.path == "/api/answers":
                from . import answers
                return self._json(answers.load(ROOT / "profiles" / profile))
            if u.path == "/api/sponsors":
                from . import sponsors
                return self._json(sponsors.overview(DB_, profile, q.get("q", ""), q.get("town", ""), scan.register(settings)))
            if u.path == "/api/dashboard":
                from . import dashboard
                prof = q.get("profile") or settings.get("active_profile", "gunjan")
                floor = scan.load_profile(prof).get("show_min_score", 40)
                return self._json(dashboard.build(DB_.con, prof, floor))
            if u.path in ("/", "/index.html"):
                html = (ROOT / "web" / "index.html").read_bytes()
                return self._send(200, html, "text/html; charset=utf-8")
            if u.path == "/api/state":
                profiles = sorted(p.name for p in (ROOT / "profiles").iterdir() if p.is_dir())
                return self._json({
                    "profile": profile, "profiles": profiles, "counts": DB_.counts(profile),
                    "person_name": scan.load_profile(profile).get("person", {}).get("name", profile.title()),
                    "last_run": DB_.last_run(profile), "scan_running": STATE["scan_running"],
                    "scan_log": STATE["scan_log"][-40:], "follow_ups": DB_.follow_ups(profile),
                    "reed_key_set": bool(settings.get("reed_api_key")),
                    "adzuna_set": bool(settings.get("adzuna_app_id") and settings.get("adzuna_app_key")),
                    "use_indeed": bool(settings.get("use_indeed")),
                    "nvidia_set": bool(settings.get("nvidia_api_key")),
                    "nvidia_model": settings.get("nvidia_model") or prepare.NVIDIA_DEFAULT_MODEL,
                    "use_ollama": bool(settings.get("use_ollama")),
                    "background_reading": bool(settings.get("background_reading")),
                    "phone_access": bool(settings.get("phone_access")),
                    "phone_url": phone.app_url(settings) if phone.is_local(self.client_address[0]) else "",
                    "phone_live": STATE.get("host") == "0.0.0.0",
                    "ntfy_topic": settings.get("ntfy_topic", "") if phone.is_local(self.client_address[0]) else bool(settings.get("ntfy_topic")),
                    "reader": reader.STATUS,
                    "ollama_model": prepare.ollama_model() if settings.get("use_ollama") else None,
                    "indeed_installed": jobspy_available(),
                    "register_loaded": len(scan.register(settings)),
                    "claude_cli": bool(prepare.claude_available()),
                    "gemini_cli": bool(prepare.gemini_available()),
                    "auto_read_top": settings.get("auto_read_top", 3),
                    "show_min_score": scan.load_profile(profile).get("show_min_score", 40),
                    "companies": scan.load_companies(),
                })
            if u.path == "/api/jobs":
                status = q.get("status", "new")
                from . import keywords, dupes
                jobs = DB_.list(profile, status if status in STATUSES else "new", full=True)
                facts = keywords.facts_text(ROOT / "profiles" / profile)
                for j in jobs:
                    j["kw"] = keywords.match(j.get("description") or "", facts) if j.get("description") else None
                    j["description"] = (j.get("description") or "")[:1500]
                if status in ("new", "ftc", "later"):
                    jobs = dupes.group(jobs)
                return self._json(jobs)
        except Exception as e:
            return self._json({"error": str(e)}, 500)
        self._send(404, b"not found", "text/plain")

    def do_POST(self):
        if not self._allowed():
            return
        u = urlparse(self.path)
        b = self._body()
        settings = scan.load_settings()
        profile = b.get("profile") or settings.get("active_profile", "gunjan")
        try:
            if u.path == "/api/scan":
                start_scan(profile)
                return self._json({"ok": True})
            if u.path == "/api/status":
                if b.get("status") not in STATUSES:
                    return self._json({"error": "bad status"}, 400)
                fields = {"status": b["status"]}
                if "notes" in b:
                    fields["notes"] = b["notes"]
                DB_.set(b["key"], profile, **fields)
                if b["status"] == "interview":
                    start_prep(b["key"], profile)
                return self._json({"ok": True})
            if u.path == "/api/prep":
                return self._json(start_prep(b["key"], profile))
            if u.path == "/api/read":
                return self._json(start_read(b["key"], profile))
            if u.path == "/api/prepare":
                return self._json(start_prepare(b["key"], profile))
            if u.path == "/api/open_folder":
                job = DB_.get(b["key"], profile)
                if job and job.get("folder"):
                    open_path(Path(job["folder"]))
                return self._json({"ok": True})
            if u.path in ("/api/open_doc", "/api/rebuild"):
                job = DB_.get(b["key"], profile)
                folder = Path(job["folder"]) if job and job.get("folder") else None
                if not folder or not (folder / "content.json").exists():
                    return self._json({"error": "No CV has been written for this job yet. Press Prepare first."}, 400)
                if u.path == "/api/rebuild":
                    notes = prepare.render(folder, profile)
                    DB_.set(b["key"], profile, notes="PDFs rebuilt from content.json" + (". " + "; ".join(notes) if notes else "."))
                    return self._json({"ok": True, "notes": notes})
                import json as _json
                files = _json.loads((folder / "content.json").read_text(encoding="utf-8")).get("files", {})
                name = files.get(b.get("kind", "cv"))
                if not name or not (folder / name).exists():
                    return self._json({"error": "PDF not found. Press Rebuild PDFs."}, 400)
                open_path(folder / name)
                return self._json({"ok": True})
            if u.path == "/api/company":
                info = detect_platform(b.get("url", ""))
                if not info:
                    return self._json({"error": "I don't recognise that careers site yet. "
                                                "Workday, SmartRecruiters, Greenhouse, Lever and Ashby links work."}, 400)
                info["name"] = b.get("name") or info.get("tenant") or info.get("slug")
                info["enabled"] = True
                comps = [c for c in scan.load_companies() if c.get("name") != info["name"]]
                scan.save_companies(comps + [info])
                return self._json({"ok": True, "company": info})
            if u.path == "/api/settings":
                for k in ("reed_api_key", "active_profile", "adzuna_app_id", "adzuna_app_key",
                          "nvidia_api_key", "nvidia_model", "ollama_model"):
                    if k in b and str(b[k]).strip():
                        settings[k] = str(b[k]).strip()
                if "use_indeed" in b:
                    settings["use_indeed"] = bool(b["use_indeed"])
                if "use_ollama" in b:
                    settings["use_ollama"] = bool(b["use_ollama"])
                if "phone_access" in b:
                    settings["phone_access"] = bool(b["phone_access"])
                    if settings["phone_access"] and not settings.get("phone_pin"):
                        settings["phone_pin"] = phone.new_pin()
                if b.get("ntfy_new_topic"):
                    settings["ntfy_topic"] = notify.new_topic()
                if "ntfy_topic" in b:
                    settings["ntfy_topic"] = str(b["ntfy_topic"]).strip()
                if b.get("ntfy_test"):
                    scan.save_settings(settings)
                    ok = notify.send(settings, "Job App", "Test: notifications are working.")
                    return self._json({"ok": ok} if ok else {"error": "Couldn't send. Check the topic and your internet."})
                if "background_reading" in b:

                    settings["background_reading"] = bool(b["background_reading"])
                    scan.save_settings(settings)
                    if settings["background_reading"]:
                        reader.start_in_background(DB_, profile)
                    else:
                        reader.stop()
                scan.save_settings(settings)
                return self._json({"ok": True})
        except Exception as e:
            return self._json({"error": str(e)}, 500)
        self._send(404, b"not found", "text/plain")


def main():
    settings = scan.load_settings()
    port = settings.get("port", 8765)
    try:
        from . import import_tracker
        import_tracker.run_if_new(DB_, settings.get("active_profile", "gunjan"), ROOT, scan.register(settings))
    except Exception as e:
        print("Could not import your application tracker:", e)
    if settings.get("background_reading"):

        reader.start_in_background(DB_, settings.get("active_profile", "gunjan"))
    host = "0.0.0.0" if settings.get("phone_access") else "127.0.0.1"
    STATE["host"] = host
    srv = ThreadingHTTPServer((host, port), Handler)
    url = f"http://127.0.0.1:{port}"
    if host == "0.0.0.0":
        print(f"Phone access is on: open {phone.app_url(settings)} on your phone (same Wi-Fi).")
    print(f"Job app running at {url}  (close this window to stop it)")
    if "--no-browser" not in sys.argv:
        threading.Timer(1.0, lambda: webbrowser.open(url)).start()
    srv.serve_forever()


if __name__ == "__main__":
    main()
