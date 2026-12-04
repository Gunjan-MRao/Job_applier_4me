"""Job sources. Every fetcher returns a list of dicts with the same keys:

    source, source_id, title, company, location, salary_min, salary_max,
    salary_text, contract, closing, posted, url, description, apply_type

apply_type is "quick" (no account usually needed) or "account" (the
employer's own portal, usually needs a sign-in) or "unknown".
"""
from __future__ import annotations

import re
import time
from urllib.parse import quote_plus, urlparse

import requests
from bs4 import BeautifulSoup

UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0 Safari/537.36"
)
SESSION = requests.Session()
SESSION.headers.update({"User-Agent": UA, "Accept-Language": "en-GB,en;q=0.9"})
TIMEOUT = 25


def job(**kw) -> dict:
    base = dict(
        source="", source_id="", title="", company="", location="",
        salary_min=None, salary_max=None, salary_text="", contract="",
        closing="", posted="", url="", description="", apply_type="unknown",
    )
    base.update({k: v for k, v in kw.items() if v is not None})
    for k in ("title", "company", "location", "description", "salary_text"):
        base[k] = re.sub(r"\s+", " ", str(base[k] or "")).strip()
    return base


def parse_salary(text: str):
    """Pull the first one or two £ amounts out of a salary string."""
    if not text:
        return None, None
    nums = []
    for m in re.finditer(r"£\s?([\d,]+(?:\.\d+)?)\s*(k)?", text, re.I):
        n = float(m.group(1).replace(",", ""))
        if m.group(2):
            n *= 1000
        nums.append(n)
    if not nums:
        return None, None
    hourly = re.search(r"an hour|per hour|/hr|p/h", text, re.I)
    if hourly:
        nums = [n * 37.5 * 52 for n in nums]
    nums = [n for n in nums if n >= 1000]
    if not nums:
        return None, None
    return min(nums), max(nums)


# ---------------------------------------------------------------- Reed (official free API)
def reed(keywords: str, location: str, api_key: str, distance: int = 50,
         min_salary: int = 0, max_results: int = 100, log=print) -> list[dict]:
    if not api_key:
        log("  Reed: no API key set, skipped (get a free one at reed.co.uk/developers/jobseeker)")
        return []
    out, skip = [], 0
    while len(out) < max_results:
        params = {"keywords": keywords, "resultsToTake": 100, "resultsToSkip": skip}
        if location:                       # no location = the whole UK
            params["locationName"] = location
            params["distanceFromLocation"] = distance
        if min_salary:
            params["minimumSalary"] = min_salary
        r = SESSION.get("https://www.reed.co.uk/api/1.0/search", params=params,
                        auth=(api_key, ""), timeout=TIMEOUT)
        r.raise_for_status()
        results = r.json().get("results", [])
        for j in results:
            lo, hi = j.get("minimumSalary"), j.get("maximumSalary")
            out.append(job(
                source="Reed", source_id=str(j.get("jobId")),
                title=j.get("jobTitle"), company=j.get("employerName"),
                location=j.get("locationName"), salary_min=lo, salary_max=hi,
                salary_text=(f"£{lo:,.0f} - £{hi:,.0f}" if lo and hi else ""),
                closing=j.get("expirationDate", ""), posted=j.get("date", ""),
                url=j.get("jobUrl"), description=j.get("jobDescription", ""),
                contract="", apply_type="quick",
            ))
        if len(results) < 100:
            break
        skip += 100
    return out[:max_results]


def reed_details(job_id: str, api_key: str) -> str:
    r = SESSION.get(f"https://www.reed.co.uk/api/1.0/jobs/{job_id}",
                    auth=(api_key, ""), timeout=TIMEOUT)
    r.raise_for_status()
    html = r.json().get("jobDescription", "")
    return BeautifulSoup(html, "html.parser").get_text(" ", strip=True)


# ---------------------------------------------------------------- NHS Jobs (public search pages)
NHS = "https://www.jobs.nhs.uk"


def nhs_jobs(keywords: str, location: str = "", distance: int = 0,
             pages: int = 2, bands: str = "BAND_5,BAND_6,BAND_7", log=print) -> list[dict]:
    out = []
    for page in range(1, pages + 1):
        url = (f"{NHS}/candidate/search/results?keyword={quote_plus(keywords)}"
               f"&payBand={bands}&page={page}")
        if location:
            url += f"&location={quote_plus(location)}&distance={distance or 50}"
        r = SESSION.get(url, timeout=TIMEOUT)
        r.raise_for_status()
        found = parse_nhs_results(r.text)
        out += found
        if len(found) < 10:
            break
        time.sleep(1)
    return out


def _field(text: str, label: str) -> str:
    m = re.search(label + r"\s*:\s*(.+?)(?=\s+(?:Salary|Date posted|Closing date|Contract type|Working pattern|Distance)\s*:|$)",
                  text, re.I)
    return m.group(1).strip() if m else ""


def parse_nhs_results(html: str) -> list[dict]:
    soup = BeautifulSoup(html, "html.parser")
    out = []
    for a in soup.select('h2 a[href*="/candidate/jobadvert/"]'):
        li = a.find_parent("li") or a.find_parent("div")
        if li is None:
            continue
        href = a["href"].split("?")[0]
        ref = href.rstrip("/").split("/")[-1]
        h3 = li.find("h3")
        company, loc = "", ""
        if h3:
            span = h3.find(["span", "div"])
            loc = span.get_text(" ", strip=True) if span else ""
            company = h3.get_text(" ", strip=True)
            if loc and company.endswith(loc):
                company = company[: -len(loc)].strip()
        text = li.get_text(" ", strip=True)
        sal = _field(text, "Salary")
        lo, hi = parse_salary(sal)
        out.append(job(
            source="NHS Jobs", source_id=ref, title=a.get_text(" ", strip=True),
            company=company, location=loc, salary_text=sal, salary_min=lo,
            salary_max=hi, contract=_field(text, "Contract type"),
            closing=_field(text, "Closing date"), posted=_field(text, "Date posted"),
            url=NHS + href, apply_type="account",
        ))
    return out


def nhs_details(url: str) -> str:
    r = SESSION.get(url, timeout=TIMEOUT)
    r.raise_for_status()
    soup = BeautifulSoup(r.text, "html.parser")
    main = soup.find("main") or soup
    return main.get_text(" ", strip=True)


# ---------------------------------------------------------------- Company career sites (ATS public feeds)
def detect_platform(url: str) -> dict | None:
    """Turn a careers-page URL into {platform, ...ids}. Returns None if unknown."""
    u = urlparse(url.strip())
    host, path = u.netloc.lower(), [p for p in u.path.split("/") if p]
    if host.endswith("myworkdayjobs.com"):
        parts = host.split(".")
        tenant, shard = parts[0], parts[1]
        site = next((p for p in path if not re.fullmatch(r"[a-z]{2}-[A-Z]{2}", p)), None)
        if site:
            return {"platform": "workday", "tenant": tenant, "shard": shard, "site": site}
    if "smartrecruiters.com" in host and path:
        return {"platform": "smartrecruiters", "slug": path[0]}
    if "greenhouse.io" in host and path:
        return {"platform": "greenhouse", "slug": path[0]}
    if "lever.co" in host and path:
        return {"platform": "lever", "slug": path[0], "eu": ".eu." in host}
    if "ashbyhq.com" in host and path:
        return {"platform": "ashby", "slug": path[0]}
    if host.endswith("amazon.jobs"):
        return {"platform": "amazon"}
    if u.path.endswith((".xml", "/rss", "/RSS", "/feed")) or "rss" in u.path.lower():
        return {"platform": "rss", "url": url.strip()}
    return None


def workday(c: dict, keywords: str, max_results: int = 60) -> list[dict]:
    base = f"https://{c['tenant']}.{c['shard']}.myworkdayjobs.com"
    api = f"{base}/wday/cxs/{c['tenant']}/{c['site']}/jobs"
    out, offset = [], 0
    while offset < max_results:
        r = SESSION.post(api, json={"appliedFacets": {}, "limit": 20, "offset": offset,
                                    "searchText": keywords}, timeout=TIMEOUT)
        r.raise_for_status()
        data = r.json()
        posts = data.get("jobPostings", [])
        for p in posts:
            path = p.get("externalPath", "")
            out.append(job(
                source="Workday", source_id=f"{c['tenant']}:{path}", title=p.get("title"),
                company=c.get("name") or c["tenant"], location=p.get("locationsText"),
                posted=p.get("postedOn", ""), url=f"{base}/en-GB/{c['site']}{path}",
                apply_type="account",
            ))
        offset += 20
        if len(posts) < 20 or offset >= data.get("total", 0):
            break
    return out


def workday_details(c: dict, external_path: str) -> str:
    base = f"https://{c['tenant']}.{c['shard']}.myworkdayjobs.com"
    r = SESSION.get(f"{base}/wday/cxs/{c['tenant']}/{c['site']}{external_path}", timeout=TIMEOUT)
    r.raise_for_status()
    info = r.json().get("jobPostingInfo", {})
    html = info.get("jobDescription", "")
    extra = " ".join(str(info.get(k, "")) for k in ("timeType", "location", "jobReqId"))
    return BeautifulSoup(html, "html.parser").get_text(" ", strip=True) + " " + extra


def smartrecruiters(c: dict, keywords: str) -> list[dict]:
    r = SESSION.get(f"https://api.smartrecruiters.com/v1/companies/{c['slug']}/postings",
                    params={"q": keywords, "country": "gb", "limit": 100}, timeout=TIMEOUT)
    r.raise_for_status()
    out = []
    for p in r.json().get("content", []):
        loc = p.get("location", {}) or {}
        out.append(job(
            source="SmartRecruiters", source_id=f"{c['slug']}:{p.get('id')}", title=p.get("name"),
            company=(p.get("company") or {}).get("name") or c.get("name") or c["slug"],
            location=", ".join(x for x in (loc.get("city"), loc.get("region")) if x),
            posted=p.get("releasedDate", ""),
            url=f"https://jobs.smartrecruiters.com/{c['slug']}/{p.get('id')}",
            contract=((p.get("typeOfEmployment") or {}).get("label") or ""),
            apply_type="quick",
        ))
    return out


def greenhouse(c: dict, keywords: str) -> list[dict]:
    r = SESSION.get(f"https://boards-api.greenhouse.io/v1/boards/{c['slug']}/jobs",
                    params={"content": "true"}, timeout=TIMEOUT)
    r.raise_for_status()
    out = []
    for p in r.json().get("jobs", []):
        desc = BeautifulSoup(BeautifulSoup(p.get("content", ""), "html.parser").get_text(),
                             "html.parser").get_text(" ", strip=True)
        out.append(job(source="Greenhouse", source_id=f"{c['slug']}:{p.get('id')}",
                       title=p.get("title"), company=c.get("name") or c["slug"],
                       location=(p.get("location") or {}).get("name", ""),
                       posted=p.get("updated_at", ""), url=p.get("absolute_url"),
                       description=desc, apply_type="quick"))
    return keyword_filter(out, keywords)


def lever(c: dict, keywords: str) -> list[dict]:
    host = "api.eu.lever.co" if c.get("eu") else "api.lever.co"
    r = SESSION.get(f"https://{host}/v0/postings/{c['slug']}", params={"mode": "json"}, timeout=TIMEOUT)
    r.raise_for_status()
    out = []
    for p in r.json():
        cat = p.get("categories", {}) or {}
        out.append(job(source="Lever", source_id=f"{c['slug']}:{p.get('id')}", title=p.get("text"),
                       company=c.get("name") or c["slug"], location=cat.get("location", ""),
                       contract=cat.get("commitment", ""), url=p.get("hostedUrl"),
                       description=p.get("descriptionPlain", ""), apply_type="quick"))
    return keyword_filter(out, keywords)


def ashby(c: dict, keywords: str) -> list[dict]:
    r = SESSION.get(f"https://api.ashbyhq.com/posting-api/job-board/{c['slug']}", timeout=TIMEOUT)
    r.raise_for_status()
    out = []
    for p in r.json().get("jobs", []):
        out.append(job(source="Ashby", source_id=f"{c['slug']}:{p.get('id')}", title=p.get("title"),
                       company=c.get("name") or c["slug"], location=p.get("location", ""),
                       contract=p.get("employmentType", ""), url=p.get("jobUrl"),
                       description=p.get("descriptionPlain", ""), posted=p.get("publishedAt", ""),
                       apply_type="quick"))
    return keyword_filter(out, keywords)


def keyword_filter(jobs: list[dict], keywords: str) -> list[dict]:
    words = [w.lower() for w in re.split(r"\s+", keywords) if len(w) > 2]
    return [j for j in jobs if any(w in j["title"].lower() for w in words)]


# ---------------------------------------------------------------- jobs.ac.uk (universities, research bodies)
JACUK = "https://www.jobs.ac.uk"


def parse_jobs_ac_uk(html: str) -> list[dict]:
    soup = BeautifulSoup(html, "html.parser")
    out, seen = [], set()
    for a in soup.select('a[href^="/job/"]'):
        href = a.get("href", "")
        m = re.match(r"/job/([A-Z0-9]+)/", href)
        if not m or m.group(1) in seen:
            continue
        # climb to the block that holds this one result
        box = a
        for _ in range(8):   # widen to the largest block that still holds only this one job
            parent = box.parent
            if parent is None or len({x.get("href") for x in parent.select('a[href^="/job/"]')}) > 1:
                break
            box = parent
        lines = [t.strip() for t in box.get_text("\n").split("\n") if t.strip()]
        title = a.get_text(" ", strip=True)
        loc = next((l.split(":", 1)[1].strip() for l in lines if l.startswith("Location:")), "")
        employer = ""
        for i, l in enumerate(lines):
            if l.startswith("Location:") and i > 0:
                employer = lines[i - 1]
                break
        sal = ""
        for i, l in enumerate(lines):
            if l.startswith("Salary:"):
                sal = l.split(":", 1)[1].strip() or (lines[i + 1] if i + 1 < len(lines) else "")
                break
        closing = ""
        for i, l in enumerate(lines):
            if l in ("Closes", "Expires") and i + 1 < len(lines):
                closing = lines[i + 1]
                break
        lo, hi = parse_salary(sal)
        seen.add(m.group(1))
        out.append(job(source="jobs.ac.uk", source_id=m.group(1), title=title, company=employer,
                       location=loc, salary_min=lo, salary_max=hi, salary_text=sal, closing=closing,
                       url=JACUK + href, apply_type="account"))
    return out


def jobs_ac_uk(keywords: str) -> list[dict]:
    r = SESSION.get(f"{JACUK}/search/", params={"keywords": keywords, "sortOrder": 1, "pageSize": 50},
                    timeout=TIMEOUT)
    r.raise_for_status()
    return parse_jobs_ac_uk(r.text)


def jobs_ac_uk_details(url: str) -> str:
    r = SESSION.get(url, timeout=TIMEOUT)
    r.raise_for_status()
    soup = BeautifulSoup(r.text, "html.parser")
    main = soup.select_one("#job-description, .job-description, main") or soup
    return main.get_text(" ", strip=True)[:12000]


# ---------------------------------------------------------------- Amazon (amazon.jobs public search)
def amazon(c: dict, keywords: str) -> list[dict]:
    r = SESSION.get("https://www.amazon.jobs/en/search.json",
                    params={"base_query": keywords, "country": "GBR", "result_limit": 100, "sort": "recent"},
                    timeout=TIMEOUT)
    r.raise_for_status()
    out = []
    for p in r.json().get("jobs", []):
        if p.get("country_code") not in (None, "GBR"):
            continue
        desc = BeautifulSoup((p.get("description") or "") + " " + (p.get("basic_qualifications") or ""),
                             "html.parser").get_text(" ", strip=True)
        out.append(job(source="Amazon", source_id=str(p.get("id_icims") or p.get("id")), title=p.get("title"),
                       company=p.get("company_name") or "Amazon", location=p.get("normalized_location") or p.get("location"),
                       posted=p.get("posted_date", ""), url="https://www.amazon.jobs" + (p.get("job_path") or ""),
                       description=desc, apply_type="account"))
    return out


# ---------------------------------------------------------------- RSS job feeds (SuccessFactors career sites, e.g. JLR)
def rss_feed(c: dict, keywords: str) -> list[dict]:
    """Any RSS job feed, e.g. a SuccessFactors careers site's sitemap.xml (JLR uses one)."""
    import xml.etree.ElementTree as ET
    r = SESSION.get(c["url"], timeout=60)
    r.raise_for_status()
    root = ET.fromstring(r.content)
    out = []
    for it in root.iter("item"):
        def val(tag):
            for child in it:
                if child.tag == tag or child.tag.endswith("}" + tag):
                    return (child.text or "").strip()
            return ""
        title = val("title")
        m = re.match(r"(.*)\(([^()]*)\)\s*$", title)
        name, loc = (m.group(1).strip(), m.group(2)) if m else (title, "")
        url = val("link")
        desc = BeautifulSoup(val("description"), "html.parser").get_text(" ", strip=True)
        out.append(job(source=c.get("name") or "Careers site", source_id=url, title=name,
                       company=c.get("name") or "", location=val("location") or loc,
                       closing=val("expiration_date"), url=url, description=desc[:12000], apply_type="account"))
    return keyword_filter(out, keywords)


# ---------------------------------------------------------------- Adzuna (official free API, whole UK)
def adzuna(keywords: str, app_id: str, app_key: str, min_salary: int = 0, days: int = 14,
           per_page: int = 50) -> list[dict]:
    if not (app_id and app_key):
        return []
    params = {"app_id": app_id, "app_key": app_key, "what": keywords, "results_per_page": per_page,
              "max_days_old": days, "sort_by": "date", "content-type": "application/json"}
    if min_salary:
        params["salary_min"] = min_salary
    r = SESSION.get("https://api.adzuna.com/v1/api/jobs/gb/search/1", params=params, timeout=TIMEOUT)
    r.raise_for_status()
    out = []
    for p in r.json().get("results", []):
        lo, hi = p.get("salary_min"), p.get("salary_max")
        guessed = str(p.get("salary_is_predicted", "0")) == "1"
        out.append(job(
            source="Adzuna", source_id=str(p.get("id")), title=re.sub(r"<.*?>", "", p.get("title") or ""),
            company=(p.get("company") or {}).get("display_name", ""),
            location=(p.get("location") or {}).get("display_name", ""),
            salary_min=None if guessed else lo, salary_max=None if guessed else hi,
            salary_text="" if guessed or not lo else (f"£{lo:,.0f} - £{hi:,.0f}" if hi and hi != lo else f"£{lo:,.0f}"),
            contract=(p.get("contract_type") or ""), posted=p.get("created", ""),
            url=p.get("redirect_url"), description=re.sub(r"<.*?>", "", p.get("description") or ""),
            apply_type="unknown"))
    return out


# ---------------------------------------------------------------- Arbeitnow UK (free, no key; jobs from company ATS sites)
def arbeitnow_uk(keywords: str, pages: int = 3) -> list[dict]:
    out = []
    for page in range(1, pages + 1):
        r = SESSION.get("https://www.arbeitnow.co.uk/api/job-board-api", params={"page": page}, timeout=TIMEOUT)
        r.raise_for_status()
        data = r.json().get("data", [])
        for p in data:
            desc = BeautifulSoup(BeautifulSoup(p.get("description") or "", "html.parser").get_text(),
                                 "html.parser").get_text(" ", strip=True)
            out.append(job(source="Arbeitnow", source_id=p.get("slug", ""), title=p.get("title"),
                           company=p.get("company_name", ""), location=p.get("location") or ("Remote" if p.get("remote") else ""),
                           url=p.get("url"), description=desc[:12000], apply_type="unknown"))
        if len(data) < 100:
            break
        time.sleep(1)
    return keyword_filter(out, keywords)


# ---------------------------------------------------------------- Indeed via JobSpy (optional, off by default)
def jobspy_available() -> bool:
    try:
        import jobspy  # noqa: F401
        return True
    except Exception:
        return False


def indeed(keywords: str, location: str = "United Kingdom", results: int = 40, hours_old: int = 168) -> list[dict]:
    """Reads Indeed UK through the open-source JobSpy library. Gentle use only: one search per job title."""
    from jobspy import scrape_jobs
    df = scrape_jobs(site_name=["indeed"], search_term=keywords, location=location, results_wanted=results,
                     hours_old=hours_old, country_indeed="UK")
    out = []
    for _, p in df.iterrows():
        def g(k):
            v = p.get(k)
            return "" if v is None or (isinstance(v, float) and v != v) else v
        lo, hi = g("min_amount") or None, g("max_amount") or None
        if lo and str(g("interval")).lower() == "hourly":
            lo, hi = lo * 37.5 * 52, (hi or lo) * 37.5 * 52
        out.append(job(source="Indeed", source_id=str(g("id") or g("job_url")), title=g("title"),
                       company=g("company"), location=g("location"), salary_min=lo, salary_max=hi,
                       salary_text=(f"£{lo:,.0f} - £{hi:,.0f}" if lo and hi else ""), posted=str(g("date_posted")),
                       contract=str(g("job_type")), url=g("job_url"), description=str(g("description"))[:12000],
                       apply_type="unknown"))
    return out


COMPANY_FETCHERS = {"workday": workday, "smartrecruiters": smartrecruiters,
                    "greenhouse": greenhouse, "lever": lever, "ashby": ashby,
                    "amazon": amazon, "rss": rss_feed}


def apply_type_from_url(url: str) -> str:
    host = urlparse(url or "").netloc.lower()
    if any(h in host for h in ("myworkdayjobs", "oraclecloud", "successfactors", "taleo",
                               "icims", "jobs.nhs.uk", "trac.jobs", "avature", "eightfold")):
        return "account"
    if any(h in host for h in ("smartrecruiters", "greenhouse", "lever.co", "ashbyhq",
                               "reed.co.uk", "workable")):
        return "quick"
    return "unknown"
