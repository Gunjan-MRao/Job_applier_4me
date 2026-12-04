"""Offline test: fake the websites, run a full scan, then drive the app's API."""
import json
import shutil
import sys
import tempfile
import threading
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

NHS_HTML = """<html><body><main><ul>
<li><div><h2><a href="/candidate/jobadvert/C9223-26-00018?keyword=x">Performance Analyst</a></h2></div>
<h3>The Shrewsbury and Telford Hospital NHS Trust <div>Shrewsbury SY2 6FG</div></h3>
<div><ul><li>Salary: <strong>£39,959 to £48,117 a year</strong></li><li>Date posted: <strong>25 November 2026</strong></li>
<li>Closing date: <strong>9 December 2026</strong></li></ul><ul><li>Contract type: <strong>Permanent</strong></li>
<li>Working pattern: <strong>Full time</strong></li></ul></div></li>
<li><div><h2><a href="/candidate/jobadvert/C9152-26-00071">Service Design Analyst</a></h2></div>
<h3>Dorset HealthCare University NHS Foundation Trust <div>Poole BH17 0RB</div></h3>
<div><ul><li>Salary: <strong>£39,959 to £48,117 a year</strong></li><li>Closing date: <strong>16 December 2026</strong></li></ul>
<ul><li>Contract type: <strong>Permanent</strong></li></ul></div></li>
</ul></main></body></html>"""

NHS_DETAIL = {
    "C9223-26-00018": "Performance reporting, SQL, Excel, KPI. Applications from job seekers who require current Skilled worker sponsorship to work in the UK are welcome and will be considered alongside all other applications.",
    "C9152-26-00071": "Process mapping, stakeholder workshops. Please note visa sponsorship for this role is unfortunately not available.",
}

REED_JSON = {"results": [
    {"jobId": 111, "employerName": "Standard Life", "jobTitle": "Incident Manager", "locationName": "Birmingham",
     "minimumSalary": 45000, "maximumSalary": 55000, "expirationDate": "16/12/2026", "date": "01/12/2026",
     "jobUrl": "https://www.reed.co.uk/jobs/incident-manager/111", "jobDescription": "Incident management, ServiceNow"},
    {"jobId": 222, "employerName": "Totally Made Up Widgets Ltd", "jobTitle": "ServiceNow Analyst (12 month FTC)",
     "locationName": "Coventry", "minimumSalary": 40000, "maximumSalary": 45000, "jobUrl": "https://www.reed.co.uk/jobs/x/222",
     "jobDescription": "ServiceNow ITIL incident"},
    {"jobId": 333, "employerName": "National Grid", "jobTitle": "Service Delivery Analyst", "locationName": "Warwick",
     "minimumSalary": 38000, "maximumSalary": 42000, "jobUrl": "https://www.reed.co.uk/jobs/x/333",
     "jobDescription": "ITSM"},
    {"jobId": 444, "employerName": "Some Hospital", "jobTitle": "Staff Nurse", "locationName": "Coventry",
     "jobUrl": "https://www.reed.co.uk/jobs/x/444", "jobDescription": "nursing"},
]}
REED_DETAIL = {
    "111": "<p>Coordinate incidents. Keep ServiceNow records accurate. ITIL. Hybrid, Birmingham.</p>",
    "222": "<p>12 month fixed term contract. ServiceNow ITIL incident.</p>",
    "333": "<p>This role is subject to National Security Vetting at Security Check (SC) level.</p>",
}


class Resp:
    def __init__(self, data=None, text=""):
        self._d, self.text, self.status_code = data, text, 200
    def json(self): return self._d
    def raise_for_status(self): pass


JAC_HTML = open("/tmp/jac.html").read() if False else """<div><div><a href="/job/DTT989/senior-business-analyst">Senior Business Analyst</a>
<div>Lancaster University</div><div>Location: Bailrigg</div><div><strong>Salary:</strong> £49,798 to £57,666</div>
<div><strong>Date Placed:</strong> 30 Nov</div></div><div><span>Closes</span><span>06 Dec</span></div></div>"""
AMAZON_JSON = {"jobs": [{"title": "Business Analyst, Last Mile", "company_name": "Amazon UK Services Ltd.", "country_code": "GBR",
               "normalized_location": "Coventry, England, GBR", "job_path": "/en/jobs/1/ba", "id_icims": "1",
               "description": "Use SQL and Excel to report KPIs to stakeholders.", "posted_date": "December 1, 2026"}]}
JLR_RSS = """<?xml version="1.0"?><rss xmlns:g="http://base.google.com/ns/1.0" version="2.0"><channel>
<item><title>IT Service Management Analyst (Gaydon, GB)</title><description><![CDATA[<p>ServiceNow incident and problem management.</p>]]></description>
<link>https://www.jaguarlandrovercareers.com/job/x/1/</link><g:location>Gaydon, GB</g:location><g:expiration_date>2027-01-03</g:expiration_date></item>
<item><title>Paint Shop Technician (Solihull, GB)</title><description>paint</description><link>https://www.jaguarlandrovercareers.com/job/y/2/</link></item>
</channel></rss>"""


ADZUNA_JSON = {"results": [{"id": 77, "title": "<strong>ServiceNow</strong> Configuration Analyst", "company": {"display_name": "Severn Trent"},
                "location": {"display_name": "Coventry, West Midlands"}, "salary_min": 42000, "salary_max": 48000,
                "salary_is_predicted": "0", "contract_type": "permanent", "redirect_url": "https://www.adzuna.co.uk/jobs/land/ad/77",
                "description": "CMDB and configuration management in ServiceNow. ITIL."}]}
ARBEIT_JSON = {"data": [{"slug": "problem-manager-1", "company_name": "Capita", "title": "Problem Manager", "location": "Birmingham",
               "url": "https://www.arbeitnow.co.uk/jobs/companies/capita/problem-manager-1", "remote": False,
               "description": "&lt;p&gt;Problem management, root cause, ITIL&lt;/p&gt;"},
               {"slug": "chef-2", "company_name": "Cafe", "title": "Chef", "location": "Leeds", "url": "https://x/2", "description": ""}]}


def fake_get(url, params=None, **kw):
    if "api.adzuna.com" in url:
        assert params["app_id"] == "AZID"
        return Resp(ADZUNA_JSON)
    if "arbeitnow.co.uk" in url:
        return Resp(ARBEIT_JSON if params.get("page") == 1 else {"data": []})
    if "jobs.ac.uk/search" in url:
        return Resp(text=JAC_HTML)
    if "jobs.ac.uk/job/" in url:
        return Resp(text="<main>Business analysis for student systems. Sponsorship may be available.</main>")
    if "amazon.jobs" in url:
        return Resp(AMAZON_JSON)
    if "jaguarlandrovercareers.com" in url:
        r = Resp(text=JLR_RSS); r.content = JLR_RSS.encode(); return r
    if "reed.co.uk/api/1.0/search" in url:
        return Resp(REED_JSON if (params or {}).get("resultsToSkip", 0) == 0 else {"results": []})
    if "reed.co.uk/api/1.0/jobs/" in url:
        return Resp({"jobDescription": REED_DETAIL.get(url.rsplit("/", 1)[-1], "")})
    if "jobs.nhs.uk/candidate/search" in url:
        return Resp(text=NHS_HTML if "page=1" in url else "<html></html>")
    if "jobs.nhs.uk/candidate/jobadvert/" in url:
        ref = url.rstrip("/").rsplit("/", 1)[-1]
        return Resp(text=f"<html><main>{NHS_DETAIL.get(ref, '')}</main></html>")
    if "api.smartrecruiters.com" in url:
        return Resp({"content": [{"id": "7440001", "name": "IT Asset and Data Analyst",
                                  "company": {"name": "UK Atomic Energy Authority"},
                                  "location": {"city": "Abingdon"}, "releasedDate": "2026-12-02"}]})
    raise AssertionError("unexpected GET " + url)


def main():
    tmp = Path(tempfile.mkdtemp())
    for item in ("app", "web", "profiles", "companies.json", "settings.json"):
        src = ROOT / item
        (shutil.copytree if src.is_dir() else shutil.copy)(src, tmp / item)
    (tmp / "data").mkdir()
    shutil.copy(ROOT / "data" / "sponsor_register.csv", tmp / "data" / "sponsor_register.csv")
    s = json.loads((tmp / "settings.json").read_text())
    s["reed_api_key"], s["port"], s["use_claude_cli"] = "TESTKEY", 8799, True
    s["adzuna_app_id"], s["adzuna_app_key"], s["use_indeed"] = "AZID", "AZKEY", False
    (tmp / "settings.json").write_text(json.dumps(s))
    sys.path.insert(0, str(tmp))
    for m in [m for m in sys.modules if m.startswith("app")]:
        del sys.modules[m]
    import app.sources as S
    S.SESSION.get = fake_get
    S.SESSION.post = lambda *a, **k: (_ for _ in ()).throw(AssertionError("no POST expected"))
    import app.scan as scan
    scan.time.sleep = lambda *_: None
    res = scan.run("gunjan", log=lambda m: None)
    print("scan:", res)

    from app.db import DB
    db = DB(tmp / "data" / "jobs.db")
    rows = {r["title"]: r for st in ("new", "ftc", "blocked") for r in db.list("gunjan", st)}
    for t, r in sorted(rows.items(), key=lambda x: -x[1]["score"]):
        print(f"  {r['status']:8} {r['score']:3}  {t[:38]:38} sponsor={r['sponsor']:8} blockers={r['blockers']} why={r['why'][:3]}")

    assert rows["Incident Manager"]["status"] == "new" and rows["Incident Manager"]["sponsor"] == "yes"
    assert rows["Performance Analyst"]["status"] == "new"
    assert "No sponsorship" in rows["Service Design Analyst"]["blockers"]
    assert rows["ServiceNow Analyst (12 month FTC)"]["status"] == "ftc"
    assert rows["Service Design Analyst"]["status"] == "blocked"
    assert "Clearance / residency" in rows["Service Delivery Analyst"]["blockers"]
    assert rows["Staff Nurse"]["score"] == 0
    assert rows["IT Asset and Data Analyst"]["sponsor"] == "yes"
    assert "Senior Business Analyst" in rows and rows["Senior Business Analyst"]["source"] == "jobs.ac.uk"
    assert "Business Analyst, Last Mile" in rows and "IT Service Management Analyst" in rows
    assert "Paint Shop Technician" not in rows
    assert rows["ServiceNow Configuration Analyst"]["source"] == "Adzuna"
    assert rows["Problem Manager"]["source"] == "Arbeitnow" and "Chef" not in rows

    # second scan: nothing new
    assert scan.run("gunjan", log=lambda m: None)["new"] == 0

    # drive the web API
    import app.server as server
    srv = server.ThreadingHTTPServer(("127.0.0.1", 8799), server.Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = "http://127.0.0.1:8799"

    def get(p): return json.loads(urllib.request.urlopen(base + p).read())
    def post(p, body):
        req = urllib.request.Request(base + p, json.dumps(body).encode(), {"Content-Type": "application/json"})
        return json.loads(urllib.request.urlopen(req).read())

    assert b"Visa Job Hunter" in urllib.request.urlopen(base + "/").read()
    st = get("/api/state?profile=gunjan")
    print("state counts:", st["counts"], "register:", st["register_loaded"])
    jobs = get("/api/jobs?status=new&profile=gunjan")
    top = jobs[0]
    print("top card:", top["title"], top["score"])
    r = post("/api/prepare", {"key": top["key"], "profile": "gunjan"})
    folder = Path(r["folder"])
    for _ in range(120):
        ready = get("/api/jobs?status=ready&profile=gunjan")
        if ready:
            break
        time.sleep(0.5)
    print("prepared folder:", folder.name, sorted(p.name for p in folder.iterdir()))
    print("notes:", ready[0]["notes"])
    assert ready[0]["key"] == top["key"]
    pdfs = sorted(p.name for p in folder.glob("*.pdf"))
    role = "_".join(top["title"].split())
    assert pdfs == [f"Gunjan_M_Rao_CV_{role}.pdf", f"Gunjan_M_Rao_Cover_Letter_{role}.pdf"], pdfs
    assert (folder / "content.json").exists() and (folder / "CHECK_ME.txt").exists()
    assert post("/api/rebuild", {"key": top["key"], "profile": "gunjan"})["ok"]
    dash = get("/api/dashboard?profile=gunjan")
    print("dashboard tiles:", dash["tiles"])
    print("today's 5:", [(t["title"], t["why"]) for t in dash["today"]])
    assert dash["today"], "Today's 5 should not be empty"
    jobs_now = get("/api/jobs?status=new&profile=gunjan")
    assert any(j.get("kw") and j["kw"]["asked"] for j in jobs_now), "keyword match missing"
    ans = get("/api/answers?profile=gunjan")
    assert any(a["label"] == "First name" and a["value"] == "Gunjan" for a in ans)
    sp = get("/api/sponsors?profile=gunjan&town=coventry")
    assert sp["results"] and isinstance(sp["hiring_now"], list)
    # interview prep is written when a job moves to Interview
    post("/api/status", {"key": top["key"], "status": "interview", "profile": "gunjan"})
    for _ in range(120):
        iv = get("/api/jobs?status=interview&profile=gunjan")
        if iv and iv[0].get("prep") and not iv[0]["prep"].startswith("Writing"):
            break
        time.sleep(0.5)
    print("prep:", iv[0]["prep"][:80])
    assert "read by" not in iv[0]["prep"] and len(iv[0]["prep"]) > 40
    post("/api/status", {"key": top["key"], "status": "applied", "profile": "gunjan"})
    assert get("/api/jobs?status=applied&profile=gunjan")[0]["applied_on"]
    c = post("/api/company", {"name": "Test Co", "url": "https://acme.wd3.myworkdayjobs.com/en-GB/External_Careers"})
    assert c["company"]["platform"] == "workday" and c["company"]["site"] == "External_Careers", c
    srv.shutdown()

    # text checker
    from app.prepare import check_text
    issues = check_text("I am excited to leverage 150+ tickets; and 47% gains.", "150+ tickets")
    print("checker flags:", issues)
    assert any("semicolon" in i for i in issues) and any("47%" in i for i in issues)
    print("\nALL TESTS PASSED")


if __name__ == "__main__":
    main()
