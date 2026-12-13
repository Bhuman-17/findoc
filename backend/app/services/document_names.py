"""Friendly document names for people: "Infosys Annual Report FY26", the real policy titles, never
"FinDoc educational policy" or a raw upload file name like AR_29313_INFY_2025_2026_U_8985411.pdf."""
from __future__ import annotations

import re

POLICY_TITLES = {
    "01": "Investment Strategy & Portfolio Allocation Guide",
    "02": "Risk Management & Exposure Policy",
    "03": "Regulatory Compliance & Financial Governance Policy",
    "04": "Market Analysis & Investment Research Guide",
    "05": "Portfolio Monitoring & Performance Evaluation Guide",
    "06": "Basel III Risk Management Summary",
    "07": "Investment Risk Assessment Framework",
}
POLICY_IDS = {f"capstone-policy-{k}": v for k, v in POLICY_TITLES.items()}
_KIND = [(re.compile(r"annual[\s_-]*report|\bAR[\s_-]", re.I), "Annual Report"),
         (re.compile(r"media[\s_-]*release|press[\s_-]*release|results?|quarter|(?<![A-Za-z])Q[1-4](?![0-9])", re.I), "Results"),
         (re.compile(r"investor[\s_-]*presentation|presentation|\bppt\b", re.I), "Investor Presentation"),
         (re.compile(r"transcript|earnings[\s_-]*call|concall", re.I), "Earnings Call Transcript")]


def _fy(text: str, fiscal_year: int | None) -> str | None:
    m = re.search(r"(?<![A-Za-z])FY\s?(\d{2,4})(?:\s*[-/]\s*(\d{2,4}))?", text, re.I)
    if m:
        end = m.group(2) or m.group(1)
        return "FY" + end[-2:]
    m = re.search(r"(20\d\d)[\s_-]+(20\d\d)", text)
    if m:
        return "FY" + m.group(2)[-2:]
    if fiscal_year:
        return "FY" + str(fiscal_year)[-2:]
    return None


def friendly_name(filename: str | None, company: str | None = None, fiscal_year: int | None = None,
                  document_id: str | None = None) -> str:
    name = str(filename or "").strip()
    if document_id in POLICY_IDS:
        return POLICY_IDS[str(document_id)]
    m = re.match(r"^(0[1-7])_[A-Za-z]", name)
    if m and m.group(1) in POLICY_TITLES:
        return POLICY_TITLES[m.group(1)]
    stem = re.sub(r"\.[A-Za-z0-9]{2,5}$", "", re.sub(r"^[0-9a-f]{12}__", "", name))
    who = (company or "").strip()
    if not who or who.lower() in {"findoc educational policy", "unknown", "document"}:
        from app.data import nse_catalog as cat
        for token in re.split(r"[\s_\-.]+", stem):
            entry = (cat.info(token.upper()) or cat.resolve(token)) if len(token) >= 3 else None
            if entry and entry["asset_type"] == "Stock":
                who = entry["name"]
                break
        if not who and stem.upper().startswith("RIL"):
            who = "Reliance Industries"
    kind = next((label for rx, label in _KIND if rx.search(stem)), None)
    quarter = re.search(r"(?<![A-Za-z])Q([1-4])(?![0-9])", stem.replace("_", " ").replace("-", " "), re.I)
    fy = _fy(stem.replace("_", " "), fiscal_year)
    if who and (kind or fy):
        parts = [who]
        if kind == "Results" and quarter:
            parts += [f"Q{quarter.group(1)}", fy, "Results"]
        else:
            parts += [kind or "Report", fy]
        return " ".join(p for p in parts if p)
    clean = re.sub(r"[_]+", " ", stem)
    clean = re.sub(r"\s+", " ", clean).strip()
    return clean[:1].upper() + clean[1:] if clean else "Document"
