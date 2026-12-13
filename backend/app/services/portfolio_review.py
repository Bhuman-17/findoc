"""Portfolio Review: a user's own holdings (uploaded or the sample capstone portfolios) checked
against the investment policies with deterministic rules. Advisory research, never an approval.

- parse_holdings: CSV / Excel -> rows (asset, type, sector, allocation %, market value);
  header names are matched loosely ("Weight %", "Holding", "Value (INR)", ...).
- save_portfolio: stores the rows in the caller's own owner-scoped tables (RLS applies).
- review: concentration limits and risk tiers from app.finance.policy (the same rules the
  capstone specialist panel uses), sector and asset-class mix, data gaps and the policy
  conflicts that need a human. No model call; every number is computed here.
"""
from __future__ import annotations

import csv
import io
import re
from collections import defaultdict
from decimal import Decimal, InvalidOperation
from typing import Any, Optional

MAX_ROWS = 500
MAX_BYTES = 2 * 1024 * 1024
UPLOADED_ID_START = 100            # samples use 1-4; uploads never collide with them

_HEADERS = {
    "asset_name": ("asset", "asset name", "holding", "holding name", "security", "security name", "name", "stock",
                   "scheme", "scheme name", "instrument", "company", "ticker", "symbol", "fund"),
    "asset_type": ("type", "asset type", "asset class", "class", "category", "instrument type"),
    "sector": ("sector", "industry", "segment"),
    "allocation_percentage": ("allocation", "allocation %", "allocation percentage", "allocation pct", "weight",
                              "weight %", "weightage", "%", "percent", "percentage", "% of portfolio", "portfolio %",
                              "% of net assets", "% to net assets"),
    "market_value": ("value", "market value", "amount", "current value", "market value (inr)", "value (inr)",
                     "value inr", "invested value", "holding value", "mv"),
}


class PortfolioFileError(ValueError):
    pass


def _norm(header: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9% ]+", " ", str(header or "").lower())).strip()


def _field_for(header: str) -> Optional[str]:
    h = _norm(header)
    for field, names in _HEADERS.items():
        if h in names:
            return field
    for field, names in _HEADERS.items():            # "Market Value (Rs)", "Weight (%)"
        if any(h.startswith(n + " ") for n in names if len(n) > 2):
            return field
    return None


def _number(value: Any) -> Optional[Decimal]:
    if value is None:
        return None
    if isinstance(value, (int, float, Decimal)):
        try:
            return Decimal(str(value))
        except InvalidOperation:
            return None
    text = re.sub(r"(?i)\b(?:rs|inr|usd)\b\.?|[₹$,%\s]", "", str(value))
    if text in ("", "-", "."):
        return None
    if text.startswith("(") and text.endswith(")"):
        text = "-" + text[1:-1]
    try:
        return Decimal(text)
    except InvalidOperation:
        return None


def _rows_from_bytes(filename: str, raw: bytes) -> list[list[Any]]:
    name = (filename or "").lower()
    if len(raw) > MAX_BYTES:
        raise PortfolioFileError("The file is larger than 2 MB. Please upload only the holdings sheet.")
    if name.endswith((".xlsx", ".xlsm")):
        try:
            from openpyxl import load_workbook
        except ImportError as exc:                       # pragma: no cover - dependency is locked
            raise PortfolioFileError("Excel support is not installed on this server.") from exc
        try:
            book = load_workbook(io.BytesIO(raw), read_only=True, data_only=True)
        except Exception as exc:
            raise PortfolioFileError("This Excel file could not be read.") from exc
        sheet = book.worksheets[0]
        return [list(r) for r, _ in zip(sheet.iter_rows(values_only=True), range(MAX_ROWS + 20))]
    if name.endswith((".csv", ".txt")):
        text = raw.decode("utf-8-sig", errors="replace")
        try:
            dialect = csv.Sniffer().sniff(text[:4096], delimiters=",;\t|")
        except csv.Error:
            dialect = csv.excel
        return [row for row, _ in zip(csv.reader(io.StringIO(text), dialect), range(MAX_ROWS + 20))]
    raise PortfolioFileError("Upload the holdings as Excel (.xlsx) or CSV. For a PDF statement, export the holdings table first.")


def parse_holdings(filename: str, raw: bytes) -> dict:
    """Return {'holdings': [...], 'notes': [...]} or raise PortfolioFileError with a plain message."""
    rows = _rows_from_bytes(filename, raw)
    header_index, mapping = None, {}
    for i, row in enumerate(rows[:15]):
        found = {}
        for j, cell in enumerate(row):
            field = _field_for(cell) if cell is not None else None
            if field and field not in found:
                found[field] = j
        if "asset_name" in found and ({"allocation_percentage", "market_value"} & set(found)):
            header_index, mapping = i, found
            break
    if header_index is None:
        raise PortfolioFileError("Could not find a holdings table. Use columns like Asset, Sector, Allocation % or Market value.")
    holdings, notes = [], []
    for row in rows[header_index + 1:]:
        cell = lambda f: row[mapping[f]] if f in mapping and mapping[f] < len(row) else None
        name = str(cell("asset_name") or "").strip()
        if not name or re.fullmatch(r"(?i)(grand )?total|sub ?total|net assets|cash & equivalents total", name):
            continue
        holdings.append({"asset_name": name[:150], "asset_type": (str(cell("asset_type") or "").strip() or None),
                         "sector": (str(cell("sector") or "").strip() or None),
                         "allocation_percentage": _number(cell("allocation_percentage")),
                         "market_value": _number(cell("market_value"))})
        if len(holdings) >= MAX_ROWS:
            notes.append(f"Only the first {MAX_ROWS} holdings were read.")
            break
    if not holdings:
        raise PortfolioFileError("The holdings table has no rows.")
    if all(h["allocation_percentage"] is None for h in holdings):
        total = sum((h["market_value"] or Decimal(0)) for h in holdings)
        if total <= 0:
            raise PortfolioFileError("Each holding needs an allocation % or a market value.")
        for h in holdings:
            if h["market_value"] is not None:
                h["allocation_percentage"] = (h["market_value"] / total * 100).quantize(Decimal("0.01"))
        notes.append("Allocation % was calculated from market values.")
    elif any(h["allocation_percentage"] is not None and Decimal(0) < h["allocation_percentage"] <= 1 for h in holdings) \
            and sum((h["allocation_percentage"] or 0) for h in holdings) <= Decimal("1.05"):
        for h in holdings:                                  # weights given as fractions (0.085)
            if h["allocation_percentage"] is not None:
                h["allocation_percentage"] *= 100
        notes.append("Weights looked like fractions and were converted to percentages.")
    return {"holdings": holdings, "notes": notes}


# ---- storage (owner-scoped tables) --------------------------------------------------------

def _session(owner: str):
    from app.db.scope import database_scope
    from app.db.session import SessionLocal
    return database_scope(owner), SessionLocal()


def list_portfolios(owner: str) -> list[dict]:
    from sqlalchemy import func, select
    from app.db.capstone_models import Portfolio, PortfolioHolding
    scope, db = _session(owner)
    with scope, db:
        counts = dict(db.execute(select(PortfolioHolding.portfolio_id, func.count()).where(PortfolioHolding.owner_sub == owner)
                                 .group_by(PortfolioHolding.portfolio_id)).all())
        rows = db.scalars(select(Portfolio).where(Portfolio.owner_sub == owner).order_by(Portfolio.portfolio_id)).all()
        return [{"portfolio_id": p.portfolio_id, "name": p.portfolio_name, "manager": p.portfolio_manager,
                 "risk_category": p.risk_category, "total_value": float(p.total_value) if p.total_value is not None else None,
                 "benchmark": p.benchmark_index, "holdings": counts.get(p.portfolio_id, 0),
                 "uploaded": p.portfolio_id >= UPLOADED_ID_START} for p in rows]


def save_portfolio(owner: str, *, name: str, risk_category: str, holdings: list[dict]) -> int:
    from sqlalchemy import func, select
    from app.db.capstone_models import Portfolio, PortfolioHolding
    if not owner or owner == "demo-public":
        raise PermissionError("A signed-in owner is required.")
    risk = risk_category if risk_category in ("Low", "Medium", "High") else "Medium"
    scope, db = _session(owner)
    with scope, db:
        pid = max(UPLOADED_ID_START, (db.scalar(select(func.max(Portfolio.portfolio_id)).where(Portfolio.owner_sub == owner)) or 0) + 1)
        hid = (db.scalar(select(func.max(PortfolioHolding.holding_id)).where(PortfolioHolding.owner_sub == owner)) or 0) + 1
        values = [h["market_value"] for h in holdings if h.get("market_value") is not None]
        db.add(Portfolio(owner_sub=owner, portfolio_id=pid, portfolio_name=(name or "My portfolio")[:150],
                         portfolio_manager="You (uploaded)", risk_category=risk,
                         total_value=sum(values) if values else None, benchmark_index=None))
        db.flush()
        for i, h in enumerate(holdings):
            db.add(PortfolioHolding(owner_sub=owner, holding_id=hid + i, portfolio_id=pid, asset_name=h["asset_name"],
                                    asset_type=h.get("asset_type"), sector=h.get("sector"),
                                    allocation_percentage=h.get("allocation_percentage"), market_value=h.get("market_value")))
        db.commit()
        return pid


def _load(owner: str, portfolio_id: int) -> tuple[Optional[dict], list[dict], list[dict]]:
    from sqlalchemy import select
    from app.db.capstone_models import AssetRiskLog, Portfolio, PortfolioHolding
    scope, db = _session(owner)
    with scope, db:
        p = db.get(Portfolio, (owner, int(portfolio_id)))
        if p is None:
            return None, [], []
        holdings = [{"portfolio_id": h.portfolio_id, "asset_name": h.asset_name, "asset_type": h.asset_type, "sector": h.sector,
                     "allocation_percentage": h.allocation_percentage, "market_value": h.market_value}
                    for h in db.scalars(select(PortfolioHolding).where(PortfolioHolding.owner_sub == owner,
                                                                       PortfolioHolding.portfolio_id == p.portfolio_id)
                                        .order_by(PortfolioHolding.holding_id))]
        risks = [{"asset_name": r.asset_name, "risk_type": r.risk_type, "risk_score": r.risk_score, "escalation_flag": r.escalation_flag,
                  "assessment_date": str(r.assessment_date) if r.assessment_date else None}
                 for r in db.scalars(select(AssetRiskLog).where(AssetRiskLog.owner_sub == owner))]
        portfolio = {"portfolio_id": p.portfolio_id, "name": p.portfolio_name, "manager": p.portfolio_manager,
                     "risk_category": p.risk_category, "total_value": p.total_value, "benchmark": p.benchmark_index}
        return portfolio, holdings, risks


# ---- the deterministic review ----------------------------------------------------------------

def evaluate(portfolio: dict, holdings: list[dict], risk_logs: list[dict]) -> dict:
    """Pure: the review for one portfolio (unit-tested without a database)."""
    from app.finance.policy import RULE_VERSION, classify_risk, concentration_checks
    from app.services.capstone_review import policy_conflicts
    checks = concentration_checks([{**h, "portfolio_id": portfolio["portfolio_id"]} for h in holdings],
                                  [{"portfolio_id": portfolio["portfolio_id"], "risk_category": portfolio.get("risk_category")}])
    breaches = [c for c in checks if c["issuer_limit_breached"]]
    listed = sum((Decimal(str(h["allocation_percentage"])) for h in holdings if h.get("allocation_percentage") is not None), Decimal(0))
    sectors, types = defaultdict(Decimal), defaultdict(Decimal)
    for h in holdings:
        w = Decimal(str(h["allocation_percentage"])) if h.get("allocation_percentage") is not None else Decimal(0)
        sectors[h.get("sector") or "Not stated"] += w
        types[h.get("asset_type") or "Not stated"] += w
    by_asset = {}
    for r in risk_logs:
        by_asset.setdefault(str(r.get("asset_name") or "").casefold(), []).append(r)
    risk_rows = []
    for h in holdings:
        for r in by_asset.get(str(h["asset_name"]).casefold(), []):
            c = classify_risk(r.get("risk_score"), r.get("escalation_flag"))
            risk_rows.append({"asset": h["asset_name"], "risk_type": r.get("risk_type"), "risk_score": r.get("risk_score"),
                              "assessment_date": r.get("assessment_date"), **c})
    no_risk = [h["asset_name"] for h in holdings if str(h["asset_name"]).casefold() not in by_asset]
    escalations = sorted({r["asset"] for r in risk_rows if r.get("mandatory_escalation")})
    tier_review = sorted({r["asset"] for r in risk_rows if r.get("human_review_required")})
    gaps = []
    if listed < Decimal("99.5"):
        gaps.append(f"Only {listed:.1f}% of the portfolio is listed; {Decimal(100) - listed:.1f}% is not in the data.")
    elif listed > Decimal("100.5"):
        gaps.append(f"Listed weights add up to {listed:.1f}%, above 100%. Check the file.")
    if no_risk:
        gaps.append("No recorded risk score for: " + ", ".join(no_risk[:8]) + ("…" if len(no_risk) > 8 else "") + ".")
    if any(h.get("sector") is None for h in holdings):
        gaps.append("Some holdings have no sector, so sector concentration is incomplete.")
    needs_review = bool(breaches or escalations or tier_review)
    top_sector = max(sectors.items(), key=lambda kv: kv[1]) if sectors else ("Not stated", Decimal(0))
    findings = {
        "portfolio_allocation": (f"{len(breaches)} of {len(checks)} holding(s) exceed the single-company limit of "
                                 f"{checks[0]['issuer_limit_pct'] if checks else '—'}% for a {portfolio.get('risk_category') or 'unrated'}-risk portfolio. "
                                 f"Largest sector: {top_sector[0]} at {top_sector[1]:.1f}%."),
        "risk_stress": (f"{len(risk_rows)} recorded risk score(s); mandatory escalation: {', '.join(escalations) or 'none'}."
                        + (f" No score recorded for {len(no_risk)} holding(s)." if no_risk else "")),
        "compliance_policy": ("Human sign-off required; automatic approval is never permitted." if needs_review
                              else "No rule requires escalation on the listed data; automatic approval is still not permitted.")
                             + " Unreconciled policy wording: " + " ".join(c["detail"] for c in policy_conflicts()),
    }
    holdings_out = [{"asset": h["asset_name"], "type": h.get("asset_type"), "sector": h.get("sector"),
                     "allocation_pct": float(h["allocation_percentage"]) if h.get("allocation_percentage") is not None else None,
                     "market_value": float(h["market_value"]) if h.get("market_value") is not None else None} for h in holdings]
    return {
        "portfolio": {**portfolio, "total_value": float(portfolio["total_value"]) if portfolio.get("total_value") is not None else None},
        "rule_version": RULE_VERSION, "holdings": holdings_out,
        "checks": [{**c, "allocation_pct": float(c["allocation_pct"]), "issuer_limit_pct": float(c["issuer_limit_pct"])} for c in checks],
        "breaches": len(breaches), "risk": risk_rows, "escalations": escalations, "tier_review": tier_review,
        "sectors": [{"name": k, "pct": float(v)} for k, v in sorted(sectors.items(), key=lambda kv: -kv[1])],
        "asset_types": [{"name": k, "pct": float(v)} for k, v in sorted(types.items(), key=lambda kv: -kv[1])],
        "listed_pct": float(listed), "gaps": gaps, "needs_human_review": needs_review, "automatic_approval": False,
        "findings": findings, "policy_conflicts": policy_conflicts(),
    }


def review(owner: str, portfolio_id: int) -> Optional[dict]:
    portfolio, holdings, risks = _load(owner, portfolio_id)
    return None if portfolio is None else evaluate(portfolio, holdings, risks)


def summary(result: dict) -> str:
    p = result["portfolio"]
    parts = [f"{p['name']} ({p.get('risk_category') or 'unrated'} risk, {len(result['holdings'])} holdings listed, {result['listed_pct']:.1f}% of weight listed)."]
    for c in result["checks"]:
        if c["issuer_limit_breached"]:
            parts.append(f"{c['asset']} is {c['allocation_pct']:g}% against a {c['issuer_limit_pct']:g}% single-company limit "
                         f"(over by {c['allocation_pct'] - c['issuer_limit_pct']:.1f} points"
                         + (f"; policy {c['policy_id']} p{c['source_page']}" if c.get('source_page') else '') + ').')
    for r in result["risk"]:
        parts.append(f"{r['asset']} {r.get('risk_type') or 'risk'} score {r.get('risk_score')} = tier {r.get('tier')} {r.get('classification')}"
                     + (" (mandatory escalation)." if r.get("mandatory_escalation") else "."))
    parts += result["gaps"]
    parts.append("Human review required." if result["needs_human_review"] else "No escalation rule triggered on the listed data.")
    return " ".join(parts)


def card(result: dict, citation_id: str) -> dict:
    p = result["portfolio"]
    return {"type": "portfolio", "citation_id": citation_id, "portfolio_id": p["portfolio_id"], "name": p["name"],
            "risk_category": p.get("risk_category"), "breaches": result["breaches"], "needs_human_review": result["needs_human_review"],
            "holdings": sorted([h for h in result["holdings"] if h["allocation_pct"] is not None], key=lambda h: -h["allocation_pct"])[:8],
            "listed_pct": result["listed_pct"],
            "checks": [{"asset": c["asset"], "allocation_pct": c["allocation_pct"], "limit_pct": c["issuer_limit_pct"],
                        "breached": c["issuer_limit_breached"]} for c in result["checks"]][:12],
            "gaps": result["gaps"][:3]}


def for_agent(owner: str, query: str) -> dict:
    """Agent tool: review the portfolio(s) the question names (all of the owner's when none is named)."""
    mine = list_portfolios(owner)
    if not mine:
        return {"available": False, "reason": "No portfolios yet: upload holdings on the Portfolio page or load the sample portfolios."}
    q = (query or "").casefold()
    named = [p for p in mine if p["name"] and (p["name"].casefold() in q or (p.get("manager") or "~").casefold().split()[0] in q)]
    chosen = named or ([p for p in mine if p["uploaded"]][-1:] if re.search(r"\b(?:my|uploaded)\b", q) else []) or mine[:4]
    reviews = [r for r in (review(owner, p["portfolio_id"]) for p in chosen[:4]) if r]
    return {"available": bool(reviews), "reviews": reviews, "reason": None if reviews else "Portfolio data unavailable."}
