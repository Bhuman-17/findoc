"""Deterministic checks for Board v2: Compliance & Policy and Document Intelligence & Data Quality.
No model calls. Each check says what was tested, the rule, the value and pass/flag."""
from __future__ import annotations

import re
from typing import Any

from app.finance.portfolio import POLICIES

# "not guaranteed" / "no guarantee" are the honest wording, not advice: negated forms are ignored.
_ADVICE = re.compile(r"\b(?:buy now|sell now|(?<!not )(?<!no )(?<!never )(?<!isn't )(?<!aren't )guarantee[ds]?|assured returns?|"
                     r"risk[- ]free returns?|sure[- ]shot|can(?:not|'t) lose|"
                     r"definitely (?:rise|go up)|will (?:surely|definitely) (?:rise|grow|double))\b", re.I)


def policy_compliance(*, mix: list[dict], risk: str, sectors: dict[str, str], single_stock: bool = False,
                      memo_text: str = "") -> dict:
    """Issuer cap and cash target of the chosen risk profile, sector concentration, advice language."""
    policy = POLICIES.get(risk) or POLICIES["balanced"]
    checks: list[dict[str, Any]] = []
    equity = [m for m in mix if m.get("symbol") != "CASH"]
    cash = next((m["pct"] for m in mix if m.get("symbol") == "CASH"), 0.0)
    over = [m for m in equity if m["pct"] > policy["issuer_cap"] + 1e-6]
    checks.append({"rule": f"No single company above {policy['issuer_cap']:g}% ({risk} profile cap)",
                   "value": f"largest {max((m['pct'] for m in equity), default=0):.1f}%", "passed": not over,
                   "detail": ", ".join(f"{m['label']} {m['pct']:.1f}%" for m in over) or "all within the cap"})
    checks.append({"rule": f"Cash at or above the {policy['cash']:g}% target", "value": f"{cash:.1f}%",
                   "passed": cash + 1e-6 >= policy["cash"], "detail": ""})
    by_sector: dict[str, float] = {}
    for m in equity:
        sec = sectors.get(m.get("symbol"), "Unknown")
        by_sector[sec] = by_sector.get(sec, 0.0) + m["pct"]
    eq_total = sum(m["pct"] for m in equity) or 1.0
    top_sector, top_pct = max(by_sector.items(), key=lambda kv: kv[1], default=("", 0.0))
    concentrated = len(equity) > 1 and top_pct / eq_total > 0.6
    checks.append({"rule": "No more than 60% of the stock money in one sector", "value": f"{top_sector} {top_pct / eq_total * 100:.0f}% of stocks" if top_sector else "n/a",
                   "passed": not concentrated, "detail": "All picks are in one sector: they tend to move together." if concentrated else ""})
    if single_stock:
        checks.append({"rule": "Diversification", "value": "1 company", "passed": False,
                       "detail": "A single stock carries company-specific risk a mix would spread out."})
    advice = sorted({m.group(0).lower() for m in _ADVICE.finditer(memo_text or "")})
    checks.append({"rule": "Research view only: no buy/sell instruction or guarantee", "value": ", ".join(advice) or "none found",
                   "passed": not advice, "detail": ""})
    flagged = [c for c in checks if not c["passed"]]
    return {"available": True, "checks": checks, "passed": not [c for c in flagged if c["rule"].startswith(("No single", "Research view"))],
            "flags": flagged, "policy": {"name": risk, **policy},
            "highlights": [("✓ " if c["passed"] else "⚠ ") + c["rule"] + f" — {c['value']}" for c in checks],
            "limitations": ["Profile caps are FinDoc's illustrative research rules, not a regulator's or your adviser's limits."]}


def advice_language(text: str) -> list[str]:
    return sorted({m.group(0).lower() for m in _ADVICE.finditer(text or "")})


def data_quality(*, fundamentals: dict[str, dict], history: dict[str, dict], report: dict | None = None) -> dict:
    """Coverage of each source per company, so gaps become memo limits instead of silent defaults."""
    rows, limits = [], []
    for sym, f in fundamentals.items():
        m = (f or {}).get("metrics") or {}
        missing = [k for k in ("revenue", "net_income", "operating_cash_flow", "pe", "total_debt") if m.get(k) is None]
        h = history.get(sym) or {}
        rows.append({"symbol": sym, "fundamentals": bool(f.get("available")), "missing": missing,
                     "annual_as_of": (f.get("as_of") or {}).get("annual"), "history_points": len(h.get("series") or []),
                     "history_as_of": h.get("as_of")})
        if not f.get("available"):
            limits.append(f"{sym}: company figures were not available; its growth, profit and valuation ratings are marked unknown.")
        elif missing:
            limits.append(f"{sym}: not reported by the source: {', '.join(k.replace('_', ' ') for k in missing)}.")
        if len(h.get("series") or []) < 105:
            limits.append(f"{sym}: less than two years of weekly prices; risk figures use what is available.")
    if report:
        if report.get("records"):
            pages = sum(1 for r in report["records"] if r.get("page"))
            rows.append({"report": report.get("filename"), "facts": len(report["records"]), "with_page": pages})
        else:
            limits.append(f"{report.get('filename') or 'Your report'}: no financial statement figures could be read from it.")
    return {"available": True, "coverage": rows, "limitations": limits,
            "highlights": [f"{r['symbol']}: figures to {r['annual_as_of'] or 'n/a'}, {r['history_points']} weekly prices" for r in rows if "symbol" in r]}
