"""CV keyword check (the idea behind Resume-Matcher): which of the advert's key skills and tools
your experience already covers, and which are missing.

"Covered" means the word or a close equivalent appears in your fact bank, so it is true for you.
Missing words are shown so Prepare can work in the ones that are honestly close, and so you know
the gaps before you apply.
"""
from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path

# term -> other ways the same thing is written (all lower case)
VOCAB = {
    "ServiceNow": ["servicenow", "service now"], "ITSM": ["itsm", "it service management"],
    "ITIL": ["itil"], "Incident management": ["incident management", "incident manager", "major incident", "incidents"],
    "Problem management": ["problem management", "problem manager", "root cause"], "Change management": ["change management", "change control"],
    "Request fulfilment": ["request fulfilment", "service request"], "CMDB": ["cmdb", "configuration management database"],
    "Configuration management": ["configuration management", "configuration items", "ci data"],
    "IT asset management": ["it asset management", "itam", "asset management", "hardware asset", "asset records"],
    "SLA management": ["sla", "service level"], "KPIs": ["kpi", "kpis", "key performance"],
    "Root cause analysis": ["root cause", "rca"], "Stakeholder management": ["stakeholder"],
    "Process mapping": ["process mapping", "process maps", "map processes", "mapped"], "Visio": ["visio"],
    "BPMN": ["bpmn"], "Requirements gathering": ["requirements gathering", "gather requirements", "business requirements", "requirements"],
    "User stories": ["user stories", "user story"], "Acceptance criteria": ["acceptance criteria"],
    "UAT": ["uat", "user acceptance"], "Agile": ["agile", "sprint", "sprints", "scrum"], "Jira": ["jira"],
    "Confluence": ["confluence"], "Azure DevOps": ["azure devops"], "Waterfall": ["waterfall"],
    "Prince2": ["prince2"], "Data quality": ["data quality", "data validation", "data accuracy", "data integrity"],
    "Data analysis": ["data analysis", "analysing data", "analyse data", "analysed", "analytics"],
    "Reporting": ["reporting", "reports", "dashboards", "dashboard"], "Excel": ["excel", "spreadsheets"],
    "SQL": ["sql"], "Python": ["python"], "Power BI": ["power bi", "powerbi"], "Tableau": ["tableau"],
    "Data visualisation": ["data visualisation", "data visualization", "visualisation"],
    "Anomaly detection": ["anomaly detection", "anomalies"], "Machine learning": ["machine learning"],
    "Microsoft 365": ["microsoft 365", "office 365", "m365"], "SharePoint": ["sharepoint"],
    "Salesforce": ["salesforce"], "SAP": [" sap "], "Dynamics 365": ["dynamics 365", "d365"],
    "Workday": ["workday"], "AWS": ["aws", "amazon web services"], "Azure": [" azure"],
    "Service desk": ["service desk", "helpdesk", "help desk"], "Escalation management": ["escalation", "escalations"],
    "Vendor management": ["vendor", "supplier", "third party", "third-party"],
    "Training and mentoring": ["training", "trained", "mentoring", "onboarding new"],
    "Continuous improvement": ["continuous improvement", "process improvement", "improvements"],
    "SOPs and documentation": ["sop", "sops", "standard operating", "documentation"],
    "Major incident management": ["major incident"], "Release management": ["release management"],
    "Business analysis": ["business analysis", "business analyst"], "Gap analysis": ["gap analysis"],
    "Workshops": ["workshop", "workshops"], "Lean / Six Sigma": ["lean", "six sigma"],
    "GDPR": ["gdpr"], "Information security": ["information security", "iso 27001"],
    "Finance data": ["finance data", "financial data", "reconcil"], "Procurement": ["procurement"],
    "Team leadership": ["team leader", "led a team", "managed a team", "people management", "line management"],
}

# words in your fact bank that show you have a term even when the exact word isn't there
ALSO_COVERS = {
    "Data analysis": ["analysed", "tracker", "dissertation"], "Reporting": ["presented", "dashboard"],
    "Requirements gathering": ["scenario feedback"], "Stakeholder management": ["bu head", "on-site managers"],
    "Team leadership": ["spoc", "managed a team"], "Vendor management": ["geodis"],
    "ITIL": ["itsm"], "Configuration management": ["cmdb"],
    "IT asset management": ["asset integrity", "assets that helped"],                      # knows ITIL well, no certificate (the CV never claims one)
    "KPIs": ["sla compliance"], "Continuous improvement": ["updated the standards", "resolution efficiency"],
    "Incident management": ["major incidents"], "Escalation management": ["escalations"],
}


@lru_cache(maxsize=4)
def _facts_lower(path: str, mtime: float) -> str:
    text = Path(path).read_text(encoding="utf-8").lower()
    # the "never claim" section must not count as having a skill
    return text.split("## never claim")[0]


def facts_text(profile_dir: Path) -> str:
    f = profile_dir / "facts.md"
    return _facts_lower(str(f), f.stat().st_mtime) if f.exists() else ""


def _has(text: str, forms: list[str]) -> bool:
    return any(re.search(r"(?<![a-z])" + re.escape(x.strip()) + r"(?![a-z])", text) if x.strip() == x else x in text
               for x in forms)


def match(advert: str, facts: str, limit: int = 14) -> dict:
    """{'asked': [...], 'have': [...], 'missing': [...], 'pct': int}"""
    ad = " " + (advert or "").lower() + " "
    asked = [term for term, forms in VOCAB.items() if _has(ad, forms)]
    have, missing = [], []
    for term in asked:
        forms = VOCAB[term] + ALSO_COVERS.get(term, [])
        (have if _has(" " + facts + " ", forms) else missing).append(term)
    pct = round(100 * len(have) / len(asked)) if asked else 0
    return {"asked": asked[:limit], "have": have[:limit], "missing": missing[:limit], "pct": pct}
