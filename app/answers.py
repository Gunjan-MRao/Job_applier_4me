"""Your form answers as one-click copy buttons (the idea behind Simplify's autofill, but you stay in control)."""
from __future__ import annotations

import re
from pathlib import Path


def load(profile_dir: Path) -> list[dict]:
    f = profile_dir / "form_answers.txt"
    if not f.exists():
        return []
    out, section = [], "Basics"
    for line in f.read_text(encoding="utf-8").splitlines():
        line = line.rstrip()
        if not line.strip() or line.isupper():
            continue
        m = re.match(r"([^:]{2,60}):\s*(.*)$", line)
        if not m:
            continue
        label, value = m.group(1).strip(), m.group(2).strip()
        if label.lower().startswith("diversity"):
            section = "Diversity questions"
            continue
        if not value:
            continue
        value = re.sub(r"\s*\((adjust|type|fill)[^)]*\)\s*$", "", value)
        if not value:
            continue
        nm = re.match(r"(.+?)\s*\(first\)\s*(.+?)\s*\(last\)", value)
        if label.lower() == "name" and nm:
            out.append({"section": section, "label": "First name", "value": nm.group(1)})
            out.append({"section": section, "label": "Last name", "value": nm.group(2)})
            continue
        if value.startswith("(") and value.endswith(")"):
            continue                      # a placeholder you haven't filled in yet
        if label.lower().startswith("right to work"):
            section = "Visa"
        elif label.lower().startswith("notice period"):
            section = "Work"
        elif label.lower().startswith("interests"):
            section = "Other"
        out.append({"section": section, "label": label, "value": value})
    return out
