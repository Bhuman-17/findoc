from __future__ import annotations

import logging
import math
import re
from collections import defaultdict
from typing import Any

from sqlalchemy import delete, select

from app.core.settings import settings
from app.db.models import (
    DocumentChunk,
    DocumentMetric,
    DocumentQuality,
    DocumentRecord,
    DocumentRisk,
    DocumentSegment,
)
from app.db.session import SessionLocal
from app.services.llm_service import llm_service

logger = logging.getLogger(__name__)

CANONICAL_METRICS = (
    "Total Revenue", "Gross Profit", "Operating Income", "Net Income", "Gross Margin", "Operating Margin",
    "Net Margin", "Cash and Cash Equivalents", "Total Debt", "Gross Debt", "Net Debt", "Total Assets",
    "Total Liabilities", "Total Equity", "Current Assets", "Current Liabilities", "Accounts Receivable", "Inventories", "Accounts Payable",
    "Cost of Revenue", "Cost of Sales", "Operating Cash Flow", "Capital Expenditure", "Acquisitions", "Dividends Paid", "Share Repurchases", "Debt Repayment",
    "Free Cash Flow", "EBITDA", "Adjusted EBITDA", "Depreciation and Amortization", "EPS", "Interest Expense",
    "Research & Development", "Sales & Marketing", "G&A", "Profit Before Tax", "Tax Expense",
    "Revenue Growth", "EBITDA Margin", "Net Debt to EBITDA", "Finance Costs", "Depreciation",
    "EBIT", "Adjusted EBIT", "EBT", "EBIT Margin", "Return on Sales",
    "R&D Intensity", "Capex Intensity",
    "Asset Turnover", "Equity Multiplier", "DuPont ROE", "Interest Coverage", "FCF Conversion",
    "Quick Ratio", "Days Sales Outstanding", "Days Inventory Outstanding", "Days Payables Outstanding", "Cash Conversion Cycle",
)

_METRIC_ALIASES = {
    "revenue": "Total Revenue",
    "total revenue": "Total Revenue",
    "gross revenue": "Total Revenue",
    "net revenue": "Total Revenue",
    "turnover": "Total Revenue",
    "net profit": "Net Income",
    "profit after tax": "Net Income",
    "pat": "Net Income",
    "profit after tax and share of profit/(loss) of associates & jvs": "Net Income",
    "profit after tax and share of profit loss of associates jvs": "Net Income",
    "cash & cash equivalents": "Cash and Cash Equivalents",
    "cash and cash equivalent": "Cash and Cash Equivalents",
    "outstanding debt": "Total Debt",
    "gross borrowings": "Gross Debt",
    "total liabilities": "Total Liabilities",
    "shareholders equity": "Total Equity",
    "shareholders' equity": "Total Equity",
    "capital expenditures": "Capital Expenditure",
    "capex": "Capital Expenditure",
    "profit before tax": "Profit Before Tax",
    "pbt": "Profit Before Tax",
    "tax expenses": "Tax Expense",
    "income tax expense": "Tax Expense",
    "finance cost": "Finance Costs",
    "finance costs": "Finance Costs",
    "ebitda margin (%)": "EBITDA Margin",
    "ebitda margin": "EBITDA Margin",
    "net debt to ebitda": "Net Debt to EBITDA",
    "research and development": "Research & Development",
    "research and development expense": "Research & Development",
    "r&d expense": "Research & Development",
    "research & development expense": "Research & Development",
    "r&d": "Research & Development",
    "research & development": "Research & Development",
    "rd expense": "Research & Development",
    "ebit margin": "EBIT Margin",
    "return on sales": "Return on Sales",
    "ros": "Return on Sales",
    "earnings before tax": "EBT",
    "accounts receivable": "Accounts Receivable",
    "trade receivables": "Accounts Receivable",
    "net cash from operating activities": "Operating Cash Flow",
    "net cash generated from operating activities": "Operating Cash Flow",
    "receivables": "Accounts Receivable",
    "inventory": "Inventories",
    "inventories": "Inventories",
    "accounts payable": "Accounts Payable",
    "trade payables": "Accounts Payable",
    "cost of revenue": "Cost of Revenue",
    "cost of sales": "Cost of Sales",
    "cost of goods sold": "Cost of Sales",
    "cogs": "Cost of Sales",
    "acquisitions": "Acquisitions",
    "dividends paid": "Dividends Paid",
    "share repurchases": "Share Repurchases",
    "debt repayment": "Debt Repayment",
}

def _canonical_metric_name(value: Any) -> str:
    raw = " ".join(str(value or "").strip().split())
    key = re.sub(r"[^a-z0-9&/()]+", " ", raw.lower()).strip()
    return _METRIC_ALIASES.get(key, raw)


def _f(value: Any) -> float | None:
    if value is None or value == "":
        return None
    if isinstance(value, (int, float)):
        return float(value) if math.isfinite(float(value)) else None
    token = str(value).strip().replace(",", "").replace("$", "").replace("₹", "").replace("%", "")
    token = token.replace("(", "-").replace(")", "")
    try:
        out = float(token)
        return out if math.isfinite(out) else None
    except Exception:
        return None


def _year(value: Any, period: str | None = None, fallback: int | None = None) -> int | None:
    try:
        if value:
            y = int(value)
            if 2000 <= y <= 2100:
                return y
    except Exception:
        pass
    match = re.search(r"\b20\d{2}\b", period or "")
    if match:
        return int(match.group(0))
    short = re.search(r"\bFY\s*'?([0-9]{2})\b", period or "", re.I)
    if short:
        return 2000 + int(short.group(1))
    return fallback


def _period(value: Any, year: int | None) -> str:
    text = " ".join(str(value or "").split())
    if text:
        text = re.sub(r"\bFY\s*'?([0-9]{2})\b", lambda m: f"FY20{m.group(1)}", text, flags=re.I)
        return text[:80]
    return f"FY{year}" if year else "Unspecified period"


def _scope(value: Any) -> str:
    text = str(value or "consolidated").strip().lower()
    if "standalone" in text or "parent" in text:
        return "standalone"
    if "segment" in text:
        return "segment"
    if "consolid" in text or "group" in text:
        return "consolidated"
    return "other"


def _currency_symbol(unit: str) -> str:
    return {"USD": "$", "INR": "₹", "EUR": "€", "GBP": "£", "JPY": "¥", "SGD": "S$"}.get(unit.upper(), "")


_SCALE_FACTORS = {
    "base": 1.0, "unit": 1.0, "units": 1.0,
    "thousand": 1_000.0, "k": 1_000.0,
    "lakh": 100_000.0, "lakhs": 100_000.0,
    "million": 1_000_000.0, "millions": 1_000_000.0, "m": 1_000_000.0,
    "crore": 10_000_000.0, "crores": 10_000_000.0, "cr": 10_000_000.0,
    "billion": 1_000_000_000.0, "billions": 1_000_000_000.0, "bn": 1_000_000_000.0, "b": 1_000_000_000.0,
    "trillion": 1_000_000_000_000.0, "trillions": 1_000_000_000_000.0, "tn": 1_000_000_000_000.0,
}


def _scale_factor(value: Any, source_display: str = "") -> tuple[str, float]:
    token = re.sub(r"[^a-z]", "", str(value or "base").lower()) or "base"
    if token in {"usd", "inr", "eur", "gbp", "jpy"}:
        token = "base"
    if token not in _SCALE_FACTORS or token == "base":
        display = (source_display or "").lower()
        for candidate in ("trillion", "billion", "crore", "million", "lakh", "thousand"):
            if re.search(rf"\b{candidate}s?\b", display):
                token = candidate
                break
        else:
            suffix = re.search(r"[-(]?\d[\d,]*(?:\.\d+)?\)?\s*(tn|bn|cr|[kmb])\b", display, re.I)
            if suffix:
                token = suffix.group(1).lower()
    return token, _SCALE_FACTORS.get(token, 1.0)


def _printed_number(source_display: str) -> float | None:
    """Parse the displayed financial amount without doing OCR or unit conversion.

    Prefer currency-prefixed or scale-suffixed values so an incidental year/date in
    source_display is not mistaken for the amount.
    """
    text = (source_display or "").replace("−", "-")
    patterns = [
        r"(?P<open>\()?\s*(?P<sign>-)?\s*[₹$€£¥]\s*(?P<num>\d[\d,]*(?:\.\d+)?)\s*(?P<close>\))?",
        r"(?P<open>\()?\s*(?P<sign>-)?\s*(?P<num>\d[\d,]*(?:\.\d+)?)\s*(?:trillions?|billions?|crores?|millions?|lakhs?|thousands?|tn|bn|cr|[kmb])\b\s*(?P<close>\))?",
        r"(?P<open>\()?\s*(?P<sign>-)?\s*(?P<num>\d[\d,]*(?:\.\d+)?)\s*(?P<close>\))?",
    ]
    match = next((m for pattern in patterns if (m := re.search(pattern, text, re.I))), None)
    if not match:
        return None
    try:
        value = float(match.group("num").replace(",", ""))
    except Exception:
        return None
    if match.group("sign") or (match.group("open") and match.group("close")):
        value = -value
    return value


def _pages_from_chunks(chunks: list[DocumentChunk]) -> list[dict[str, Any]]:
    """Prefer persisted page-parent nodes; reconstruct pages for older knowledge bases."""
    parents = [
        c for c in chunks
        if (c.metadata_json or {}).get("chunk_level") == "page_parent" or c.content_type == "page_parent"
    ]
    if parents:
        return [
            {"page": c.page_number, "text": c.chunk_text, "section": c.section}
            for c in sorted(parents, key=lambda x: ((x.page_number or 0), x.id))
        ]

    grouped: dict[int | None, list[DocumentChunk]] = defaultdict(list)
    for chunk in chunks:
        grouped[chunk.page_number].append(chunk)
    pages = []
    for page_no, rows in sorted(grouped.items(), key=lambda kv: (kv[0] or 0)):
        rows.sort(key=lambda r: r.id)
        pages.append({
            "page": page_no,
            "text": "\n\n".join(r.chunk_text for r in rows),
            "section": next((r.section for r in rows if r.section), None),
        })
    return pages


# Reasoning models spend part of the completion budget before writing JSON; 3000 left 10-page batches empty.
EXTRACT_COMPLETION_TOKENS = 12000


def _page_batches(pages: list[dict[str, Any]]) -> list[list[dict[str, Any]]]:
    """Create bounded map batches without silently truncating oversized pages.

    A dense notes page or OCR-heavy image can exceed the configured character budget.
    Such a page is split into same-page parts so every character remains eligible for
    structured extraction instead of being cut off by a global corpus slice.
    """
    max_pages = max(1, settings.structured_batch_pages)
    max_chars = max(8000, settings.structured_batch_chars)
    expanded: list[dict[str, Any]] = []
    for page in pages:
        text = page.get("text") or ""
        if len(text) <= max_chars:
            expanded.append(page)
            continue
        for part_no, start in enumerate(range(0, len(text), max_chars), start=1):
            expanded.append({
                **page,
                "text": text[start:start + max_chars],
                "section": f"{page.get('section') or 'Page'} · part {part_no}",
            })

    batches: list[list[dict[str, Any]]] = []
    buf: list[dict[str, Any]] = []
    chars = 0
    for page in expanded:
        page_chars = len(page.get("text") or "")
        if buf and (len(buf) >= max_pages or chars + page_chars > max_chars):
            batches.append(buf)
            buf, chars = [], 0
        buf.append(page)
        chars += page_chars
    if buf:
        batches.append(buf)
    return batches


EXTRACT_SYSTEM = """You are FinDoc's high-precision structured financial extraction engine.
Extract facts ONLY from the supplied page batch. Never invent or infer a reported value that is absent.
This is one batch from a potentially hundreds-of-pages report, so preserve page and period metadata exactly.

Return JSON only with this shape:
{
  "company_name": "string or null",
  "metrics": [{
    "name": "canonical metric name",
    "period": "FY2025 | Q2 FY2025 | 1H FY2025 | as-of date | exact source period",
    "year": 2025,
    "raw_value": 123.45,
    "scale": "base|thousand|million|billion|trillion|lakh|crore",
    "unit": "USD|INR|EUR|GBP|JPY|SGD|%|ratio|count|USD/share|INR/share|SGD/share|other",
    "source_display": "exact source-style value including scale, e.g. ₹ 258,027 crore or $2,480M",
    "page": 1,
    "scope": "consolidated|standalone|segment|other",
    "segment": "company-level|null|exact segment name such as Automotive or Mercedes-Benz Cars",
    "confidence": 0.0
  }],
  "segments": [{
    "name": "segment name", "period": "...", "year": 2025, "revenue": 123.45,
    "scale": "base|thousand|million|billion|trillion|lakh|crore",
    "currency": "USD|INR|EUR|GBP|JPY|SGD|other", "growth_pct": 12.3, "page": 1, "confidence": 0.0
  }],
  "risks": [{"title":"...","category":"...","severity":"High|Medium|Low","page":1,"excerpt":"short source-grounded excerpt"}],
  "warnings": ["only extraction-specific ambiguity/conflict warnings"]
}

Rules:
1. For monetary facts, raw_value is the numeric amount AS PRINTED before applying the table scale. Put the scale in the separate scale field. Example: ₹258,027 crore => raw_value=258027, scale="crore", unit="INR"; a USD-millions table showing 2,480 => raw_value=2480, scale="million", unit="USD". FinDoc applies the scale deterministically after extraction.
2. Preserve the exact source-style amount in source_display so FinDoc can show the report's native scale. If the scale appears only in the table header, include it in source_display (for example "USD millions: 2,480").
3. Do not convert currencies. Do not label INR values as USD.
4. For Capital Expenditure / Capex store the positive outflow magnitude even if the source uses parentheses; this supports deterministic FCF = OCF - Capex.
5. Distinguish periods. Q2 FY2025, 1H FY2025 and FY2025 are separate observations even though they share year=2025.
5a. IMPORTANT: When a table contains multiple period columns (for example FY2025 and FY2024), emit a separate metric observation for EVERY visible period column. Do not extract only the latest period. Comparative columns are required for trends, earnings quality and working-capital analysis.
6. Prefer consolidated/group figures when both consolidated and standalone are shown, but extract both with the correct scope label. For segment-specific figures set scope="segment" and populate segment with the exact segment name. Example: an Automotive EBIT margin should be name="EBIT Margin", scope="segment", segment="Automotive". Never merge segment metrics into group metrics.
7. Use canonical metric names when applicable: """ + ", ".join(CANONICAL_METRICS) + ".\n8. Do not derive EBITDA if it is not explicitly disclosed. Do not perform arithmetic in extraction.\n9. confidence reflects extraction certainty, not business quality."


class StructuredFinancialExtractor:
    def _extract_batch(self, batch: list[dict[str, Any]]) -> dict[str, Any]:
        corpus = "\n\n".join(
            f"[PAGE {p.get('page') or 'n/a'} | SECTION {p.get('section') or 'n/a'}]\n{p.get('text') or ''}"
            for p in batch
        )
        try:
            return llm_service.json(EXTRACT_SYSTEM, corpus, max_completion_tokens=EXTRACT_COMPLETION_TOKENS)
        except ValueError:   # includes json.JSONDecodeError: empty or cut-off output
            if len(batch) < 2:
                raise
            # A dense batch can exhaust the output budget; retry once as two halves and merge their lists.
            half = len(batch) // 2
            merged: dict[str, Any] = {}
            for part in (batch[:half], batch[half:]):
                text = "\n\n".join(f"[PAGE {p.get('page') or 'n/a'} | SECTION {p.get('section') or 'n/a'}]\n{p.get('text') or ''}"
                                   for p in part)
                obj = llm_service.json(EXTRACT_SYSTEM, text, max_completion_tokens=EXTRACT_COMPLETION_TOKENS)
                for key, value in obj.items():
                    if isinstance(value, list):
                        merged.setdefault(key, []).extend(value)
                    else:
                        merged.setdefault(key, value)
            return merged

    @staticmethod
    def _normalize_metric(item: dict[str, Any], fallback_year: int | None) -> dict[str, Any] | None:
        name = _canonical_metric_name(item.get("name"))
        value = _f(item.get("raw_value"))
        if not name or value is None:
            return None
        y = _year(item.get("year"), str(item.get("period") or ""), fallback_year)
        period = _period(item.get("period"), y)
        unit = str(item.get("unit") or "other").strip()[:40]
        source_display = str(item.get("source_display") or "").strip()[:200]
        scale, factor = _scale_factor(item.get("scale"), source_display)
        if unit.upper() not in {"%", "RATIO", "COUNT"} and "/SHARE" not in unit.upper():
            printed = _printed_number(source_display)
            # When a source scale is known, prefer the literal printed number and
            # apply the multiplier ourselves. This protects against an LLM that
            # accidentally performs (or double-performs) crore/million arithmetic.
            if factor != 1.0 and printed is not None:
                value = printed
            value *= factor
        else:
            scale, factor = "base", 1.0
        if name.lower() in {"capital expenditure", "capex"}:
            value = abs(value)
            name = "Capital Expenditure"
        return {
            "name": name[:160],
            "year": y,
            "period": period,
            "value": value,
            "unit": unit,
            "scale": scale,
            "page": item.get("page"),
            "scope": _scope(item.get("scope")),
            "segment": (str(item.get("segment") or "").strip()[:180] or None),
            "confidence": max(0.0, min(1.0, _f(item.get("confidence")) or 0.75)),
            "source_display": source_display,
            "derived": False,
            "formula": None,
        }

    @staticmethod
    def _normalize_segment(item: dict[str, Any], fallback_year: int | None) -> dict[str, Any] | None:
        name = str(item.get("name") or "").strip()
        revenue = _f(item.get("revenue"))
        if not name or revenue is None:
            return None
        y = _year(item.get("year"), str(item.get("period") or ""), fallback_year)
        scale, factor = _scale_factor(item.get("scale"))
        revenue *= factor
        return {
            "name": name[:180],
            "year": y,
            "period": _period(item.get("period"), y),
            "revenue": revenue,
            "scale": scale,
            "currency": str(item.get("currency") or "other")[:20],
            "growth_pct": _f(item.get("growth_pct")),
            "page": item.get("page"),
            "confidence": max(0.0, min(1.0, _f(item.get("confidence")) or 0.75)),
        }

    def _merge_metrics(self, candidates: list[dict[str, Any]], warnings: list[str]) -> list[dict[str, Any]]:
        merged: dict[tuple[str, str, str, str, str], dict[str, Any]] = {}
        for row in candidates:
            key = (row["name"].casefold(), row["period"].casefold(), row["unit"].casefold(), row["scope"], str(row.get("segment") or "").casefold())
            prior = merged.get(key)
            if not prior:
                merged[key] = row
                continue
            a, b = float(prior["value"]), float(row["value"])
            same = math.isclose(a, b, rel_tol=0.005, abs_tol=max(0.01, abs(a) * 0.0005))
            if not same:
                warnings.append(
                    f"Conflicting disclosure for {row['name']} ({row['period']}, {row['scope']}): "
                    f"pages {prior.get('page')} and {row.get('page')} contain different values; higher-confidence extraction retained."
                )
            if row["confidence"] > prior["confidence"]:
                merged[key] = row
        return list(merged.values())

    @staticmethod
    def _derive(metrics: list[dict[str, Any]]) -> list[dict[str, Any]]:
        by: dict[tuple[str, str, str, str], dict[str, Any]] = {}
        for row in metrics:
            key = (row["name"].casefold(), row["period"], row["scope"], str(row.get("segment") or "").casefold())
            # Prefer consolidated when duplicated elsewhere, but never cross scopes.
            by[key] = row

        derived: list[dict[str, Any]] = []

        def get(name: str, period: str, scope: str, segment: str | None = None) -> dict[str, Any] | None:
            return by.get((name.casefold(), period, scope, str(segment or "").casefold()))

        def add(name: str, base: dict[str, Any], value: float | None, unit: str, formula: str) -> None:
            if value is None or not math.isfinite(float(value)):
                return
            key = (name.casefold(), base["period"], base["scope"], str(base.get("segment") or "").casefold())
            if key in by:
                return
            row = {
                "name": name, "year": base["year"], "period": base["period"], "value": float(value), "unit": unit,
                "page": None, "scope": base["scope"], "segment": base.get("segment"), "confidence": 1.0, "source_display": "", "scale": "base", "derived": True,
                "formula": formula,
            }
            by[key] = row
            derived.append(row)

        groups = sorted({(m["period"], m["scope"], str(m.get("segment") or "")) for m in metrics})
        for period, scope, segment in groups:
            rev = get("Total Revenue", period, scope, segment)
            gp = get("Gross Profit", period, scope, segment)
            op = get("Operating Income", period, scope, segment)
            ni = get("Net Income", period, scope, segment)
            ca = get("Current Assets", period, scope, segment)
            cl = get("Current Liabilities", period, scope, segment)
            debt = get("Total Debt", period, scope, segment) or get("Gross Debt", period, scope, segment)
            eq = get("Total Equity", period, scope, segment)
            cash = get("Cash and Cash Equivalents", period, scope, segment)
            ocf = get("Operating Cash Flow", period, scope, segment)
            capex = get("Capital Expenditure", period, scope, segment)
            assets = get("Total Assets", period, scope, segment)
            ebitda = get("EBITDA", period, scope, segment) or get("Adjusted EBITDA", period, scope, segment)
            finance_cost = get("Finance Costs", period, scope, segment) or get("Interest Expense", period, scope, segment)
            receivables = get("Accounts Receivable", period, scope, segment)
            inventory = get("Inventories", period, scope, segment)
            payables = get("Accounts Payable", period, scope, segment)
            cogs = get("Cost of Sales", period, scope, segment) or get("Cost of Revenue", period, scope, segment)

            if rev and rev["value"]:
                if gp and gp["unit"] == rev["unit"]:
                    add("Gross Margin", rev, gp["value"] / rev["value"] * 100, "%", "Gross Profit / Total Revenue × 100")
                if op and op["unit"] == rev["unit"]:
                    add("Operating Margin", rev, op["value"] / rev["value"] * 100, "%", "Operating Income / Total Revenue × 100")
                if ni and ni["unit"] == rev["unit"]:
                    add("Net Margin", rev, ni["value"] / rev["value"] * 100, "%", "Net Income / Total Revenue × 100")
                rd = get("Research & Development", period, scope, segment)
                if rd and rd["unit"] == rev["unit"]:
                    add("R&D Intensity", rev, abs(rd["value"]) / rev["value"] * 100, "%", "Research & Development / Total Revenue × 100")
                capex_for_intensity = get("Capital Expenditure", period, scope, segment)
                if capex_for_intensity and capex_for_intensity["unit"] == rev["unit"]:
                    add("Capex Intensity", rev, abs(capex_for_intensity["value"]) / rev["value"] * 100, "%", "Capital Expenditure / Total Revenue × 100")
                ebit = get("EBIT", period, scope, segment)
                if ebit and ebit["unit"] == rev["unit"]:
                    add("EBIT Margin", rev, ebit["value"] / rev["value"] * 100, "%", "EBIT / Total Revenue × 100")
                if ebitda and ebitda["unit"] == rev["unit"]:          # v1.2: a reported EBITDA margin still wins in queries
                    add("EBITDA Margin", rev, ebitda["value"] / rev["value"] * 100, "%", "EBITDA / Total Revenue × 100")
            if ca and cl and ca["unit"] == cl["unit"] and cl["value"]:
                add("Current Ratio", ca, ca["value"] / cl["value"], "ratio", "Current Assets / Current Liabilities")
                if inventory and inventory["unit"] == ca["unit"]:
                    add("Quick Ratio", ca, (ca["value"] - abs(inventory["value"])) / cl["value"], "ratio", "(Current Assets - Inventories) / Current Liabilities")
            if rev and receivables and rev["unit"] == receivables["unit"] and rev["value"]:
                add("Days Sales Outstanding", receivables, abs(receivables["value"]) / abs(rev["value"]) * 365, "count", "Accounts Receivable / Revenue × 365")
            if cogs and inventory and cogs["unit"] == inventory["unit"] and cogs["value"]:
                add("Days Inventory Outstanding", inventory, abs(inventory["value"]) / abs(cogs["value"]) * 365, "count", "Inventories / Cost of Sales × 365")
            if cogs and payables and cogs["unit"] == payables["unit"] and cogs["value"]:
                add("Days Payables Outstanding", payables, abs(payables["value"]) / abs(cogs["value"]) * 365, "count", "Accounts Payable / Cost of Sales × 365")
            if debt and eq and debt["unit"] == eq["unit"] and eq["value"]:
                add("Debt to Equity", debt, debt["value"] / eq["value"], "ratio", "Total Debt / Total Equity")
            if ni and assets and ni["unit"] == assets["unit"] and assets["value"]:
                add("ROA", ni, ni["value"] / assets["value"] * 100, "%", "Net Income / Total Assets × 100")
            if ni and eq and ni["unit"] == eq["unit"] and eq["value"]:
                add("ROE", ni, ni["value"] / eq["value"] * 100, "%", "Net Income / Total Equity × 100")
            if rev and assets and rev["unit"] == assets["unit"] and assets["value"]:
                add("Asset Turnover", rev, rev["value"] / assets["value"], "ratio", "Total Revenue / Total Assets")
            if assets and eq and assets["unit"] == eq["unit"] and eq["value"]:
                add("Equity Multiplier", assets, assets["value"] / eq["value"], "ratio", "Total Assets / Total Equity")
            if ni and rev and assets and eq and len({ni["unit"], rev["unit"], assets["unit"], eq["unit"]}) == 1 and all(x["value"] for x in (rev, assets, eq)):
                dupont = (ni["value"] / rev["value"]) * (rev["value"] / assets["value"]) * (assets["value"] / eq["value"]) * 100
                add("DuPont ROE", ni, dupont, "%", "(Net Income / Revenue) × (Revenue / Assets) × (Assets / Equity) × 100")
            if op and finance_cost and op["unit"] == finance_cost["unit"] and finance_cost["value"]:
                add("Interest Coverage", op, op["value"] / abs(finance_cost["value"]), "ratio", "Operating Income / Finance Costs")
            # Never synthesize a management-defined "Free Cash Flow" KPI from generic
            # OCF-capex arithmetic. Company FCF definitions often exclude/adjust finance,
            # working-capital or other items. Keep the deterministic arithmetic under a
            # separate name so a reported FCF always remains the source of truth.
            if ocf and capex and ocf["unit"] == capex["unit"]:
                add("Simple OCF less Capex", ocf, ocf["value"] - abs(capex["value"]), ocf["unit"], "Operating Cash Flow - Capital Expenditure")
            fcf = get("Free Cash Flow", period, scope, segment) or next((d for d in derived if d["name"] == "Simple OCF less Capex" and d["period"] == period and d["scope"] == scope), None)
            if fcf and ni and fcf["unit"] == ni["unit"] and ni["value"]:
                add("FCF Conversion", fcf, fcf["value"] / ni["value"] * 100, "%", "Free Cash Flow / Net Income × 100")
            if debt and cash and debt["unit"] == cash["unit"]:
                add("Net Debt", debt, debt["value"] - cash["value"], debt["unit"], "Total Debt - Cash and Cash Equivalents")
            net_debt = get("Net Debt", period, scope, segment) or next((d for d in derived if d["name"] == "Net Debt" and d["period"] == period and d["scope"] == scope), None)
            if net_debt and ebitda and net_debt["unit"] == ebitda["unit"] and ebitda["value"]:
                add("Net Debt to EBITDA", net_debt, net_debt["value"] / ebitda["value"], "ratio", "Net Debt / EBITDA")
            dso = get("Days Sales Outstanding", period, scope, segment) or next((d for d in derived if d["name"] == "Days Sales Outstanding" and d["period"] == period and d["scope"] == scope and str(d.get("segment") or "") == segment), None)
            dio = get("Days Inventory Outstanding", period, scope, segment) or next((d for d in derived if d["name"] == "Days Inventory Outstanding" and d["period"] == period and d["scope"] == scope and str(d.get("segment") or "") == segment), None)
            dpo = get("Days Payables Outstanding", period, scope, segment) or next((d for d in derived if d["name"] == "Days Payables Outstanding" and d["period"] == period and d["scope"] == scope and str(d.get("segment") or "") == segment), None)
            if dso and dio and dpo:
                add("Cash Conversion Cycle", dso, dso["value"] + dio["value"] - dpo["value"], "count", "DSO + DIO - DPO")

        # YoY revenue growth is valid only across like-for-like periods and currencies.
        # This handles annual, Q2-vs-Q2 and 1H-vs-1H disclosures without ever comparing
        # a quarter to a full fiscal year.
        revenue_rows = [m for m in metrics + derived if m["name"] == "Total Revenue" and m.get("year")]
        by_period_family: dict[tuple[str, str, str, str], list[dict[str, Any]]] = defaultdict(list)
        for row in revenue_rows:
            family = re.sub(r"20\d{2}", "{YEAR}", row["period"], flags=re.I)
            by_period_family[(row["scope"], str(row.get("segment") or "").casefold(), row["unit"], family.casefold())].append(row)
        for rows in by_period_family.values():
            rows.sort(key=lambda r: r["year"] or 0)
            for prev, cur in zip(rows, rows[1:]):
                if cur["year"] == prev["year"] + 1 and prev["value"]:
                    add(
                        "Revenue Growth", cur, (cur["value"] - prev["value"]) / prev["value"] * 100, "%",
                        f"(Revenue {cur['period']} - Revenue {prev['period']}) / Revenue {prev['period']} × 100",
                    )
        return derived

    @staticmethod
    def _consistency_checks(metrics: list[dict[str, Any]]) -> list[str]:
        """Run deterministic accounting cross-checks on extracted observations.

        These checks never overwrite source facts. They surface extraction or filing
        inconsistencies for human review and are particularly useful on dense tables.
        """
        warnings: list[str] = []
        groups: dict[tuple[str, str, str], dict[str, dict[str, Any]]] = defaultdict(dict)
        for row in metrics:
            if row.get("derived"):
                continue
            groups[(row["period"], row["scope"], str(row.get("segment") or ""))][row["name"]] = row

        def comparable(*rows: dict[str, Any] | None) -> bool:
            present = [r for r in rows if r]
            return bool(present) and len({r.get("unit") for r in present}) == 1

        def close(actual: float, expected: float, rel: float = 0.012) -> bool:
            return math.isclose(actual, expected, rel_tol=rel, abs_tol=max(1.0, abs(expected) * 0.002))

        for (period, scope, segment), bucket in groups.items():
            rev, gp = bucket.get("Total Revenue"), bucket.get("Gross Profit")
            op, ni = bucket.get("Operating Income"), bucket.get("Net Income")
            gm, om, nm = bucket.get("Gross Margin"), bucket.get("Operating Margin"), bucket.get("Net Margin")
            ocf, capex, fcf = bucket.get("Operating Cash Flow"), bucket.get("Capital Expenditure"), bucket.get("Free Cash Flow")
            debt = bucket.get("Total Debt") or bucket.get("Gross Debt")
            cash, net_debt = bucket.get("Cash and Cash Equivalents"), bucket.get("Net Debt")
            assets, liabilities, equity = bucket.get("Total Assets"), bucket.get("Total Liabilities"), bucket.get("Total Equity")

            for reported, numerator, label in ((gm, gp, "Gross Margin"), (om, op, "Operating Margin"), (nm, ni, "Net Margin")):
                if reported and rev and numerator and comparable(rev, numerator) and rev["value"]:
                    expected = numerator["value"] / rev["value"] * 100
                    if not close(reported["value"], expected, rel=0.02):
                        warnings.append(
                            f"Consistency check: {label} for {period} ({scope}) is {reported['value']:.2f}% but source line items imply {expected:.2f}%. Verify the table/scale."
                        )
            if ocf and capex and fcf and comparable(ocf, capex, fcf):
                expected = ocf["value"] - abs(capex["value"])
                if not close(fcf["value"], expected):
                    warnings.append(
                        f"Consistency check: Free Cash Flow for {period} ({scope}) does not reconcile to Operating Cash Flow - Capex. Verify signs/units."
                    )
            if debt and cash and net_debt and comparable(debt, cash, net_debt):
                expected = debt["value"] - cash["value"]
                if not close(net_debt["value"], expected):
                    warnings.append(
                        f"Consistency check: Net Debt for {period} ({scope}) does not reconcile to Debt - Cash. The filing may use a broader cash/debt definition; review the cited note."
                    )
            if assets and liabilities and equity and comparable(assets, liabilities, equity):
                expected = liabilities["value"] + equity["value"]
                if not close(assets["value"], expected, rel=0.006):
                    warnings.append(
                        f"Consistency check: Assets != Liabilities + Equity for {period} ({scope}) within tolerance. Verify extraction, scope and units."
                    )
        return warnings

    def extract(self, document_uid: str, *, extracted_payload: dict | None = None) -> dict[str, Any]:
        with SessionLocal() as db:
            chunks = list(db.scalars(
                select(DocumentChunk).where(DocumentChunk.document_uid == document_uid).order_by(DocumentChunk.page_number, DocumentChunk.id)
            ).all())
        if not chunks:
            return {"metrics": 0, "segments": 0, "risks": 0, "warnings": ["No chunks available"]}

        company = chunks[0].company_name
        fiscal_year = chunks[0].fiscal_year
        pages = _pages_from_chunks(chunks)
        batches = _page_batches(pages)
        if extracted_payload is not None:batches=[pages]
        metric_candidates: list[dict[str, Any]] = []
        segment_candidates: list[dict[str, Any]] = []
        risks: list[dict[str, Any]] = []
        warnings: list[str] = []

        for batch_no, batch in enumerate(batches, start=1):
            try:
                obj = extracted_payload if extracted_payload is not None else self._extract_batch(batch)
            except Exception as exc:
                page_range = f"{batch[0].get('page')}-{batch[-1].get('page')}" if batch else "unknown"
                logger.warning("Structured extraction batch %s failed: %s", batch_no, exc)
                warnings.append(f"Structured extraction batch {batch_no} (pages {page_range}) failed: {exc}")
                continue

            candidate_company = str(obj.get("company_name") or "").strip()
            if candidate_company and candidate_company.lower() not in {"unknown", "null", "none"}:
                company = candidate_company[:255]
            for item in obj.get("metrics") or []:
                row = self._normalize_metric(item, fiscal_year)
                if row:
                    metric_candidates.append(row)
            for item in obj.get("segments") or []:
                row = self._normalize_segment(item, fiscal_year)
                if row:
                    segment_candidates.append(row)
            for item in obj.get("risks") or []:
                title = str(item.get("title") or "").strip()
                if title:
                    risks.append({
                        "title": title[:220],
                        "category": str(item.get("category") or "Financial / Operating")[:100],
                        "severity": str(item.get("severity") or "Medium")[:30],
                        "page": item.get("page"),
                        "excerpt": str(item.get("excerpt") or "")[:1400],
                    })
            warnings.extend(str(x)[:500] for x in (obj.get("warnings") or []) if str(x).strip())

        metrics = self._merge_metrics(metric_candidates, warnings)
        reported_metrics = list(metrics)
        metrics.extend(self._derive(metrics))
        warnings.extend(self._consistency_checks(reported_metrics))

        # Segment dedupe by name/period; keep the most confident observation.
        seg_map: dict[tuple[str, str], dict[str, Any]] = {}
        for row in segment_candidates:
            key = (row["name"].casefold(), row["period"].casefold())
            prior = seg_map.get(key)
            if prior is None or row["confidence"] > prior["confidence"]:
                seg_map[key] = row
        segments = list(seg_map.values())

        risk_map: dict[tuple[str, Any], dict[str, Any]] = {}
        for row in risks:
            key = (row["title"].casefold(), row.get("page"))
            risk_map[key] = row
        risks = list(risk_map.values())

        years = sorted({m["year"] for m in metrics if m.get("year")})
        names = {m["name"].casefold() for m in metrics}
        if "ebitda" not in names and "adjusted ebitda" not in names:
            warnings.append("EBITDA not disclosed in extracted evidence - FinDoc will not infer it without an explicit reconciliation.")
        if len(batches) > 1:
            warnings.append(f"Large-document map-reduce extraction processed the report in {len(batches)} bounded page batches; no fixed 70k-character truncation was used.")
        warnings = list(dict.fromkeys(warnings))[:80]

        page_count = len({p.get("page") for p in pages if p.get("page") is not None}) or len(pages)
        coverage = 0.15 if page_count else 0.0
        completeness = min(1.0, (len(metrics) / 24) * 0.50 + (len(segments) / 4) * 0.18 + (len(risks) / 6) * 0.17 + coverage)

        with SessionLocal() as db:
            record = db.scalar(select(DocumentRecord).where(DocumentRecord.document_uid == document_uid))
            if record:
                record.company_name = company
                if years:
                    record.fiscal_year = max(years)
            db.execute(delete(DocumentMetric).where(DocumentMetric.document_uid == document_uid))
            db.execute(delete(DocumentSegment).where(DocumentSegment.document_uid == document_uid))
            db.execute(delete(DocumentRisk).where(DocumentRisk.document_uid == document_uid))
            db.execute(delete(DocumentQuality).where(DocumentQuality.document_uid == document_uid))

            for m in metrics:
                db.add(DocumentMetric(
                    document_uid=document_uid,
                    company_name=company,
                    fiscal_year=m["year"],
                    metric_name=m["name"],
                    metric_group="derived" if m["derived"] else "reported",
                    raw_value=m["value"],
                    unit=m["unit"],
                    source_page=m["page"],
                    formula=m["formula"],
                    is_derived=m["derived"],
                    metadata_json={
                        "period": m["period"], "scope": m["scope"], "segment": m.get("segment"), "source_display": m["source_display"],
                        "source_scale": m.get("scale", "base"), "extraction_confidence": m["confidence"], "currency_symbol": _currency_symbol(m["unit"]),
                    },
                ))
            for x in segments:
                db.add(DocumentSegment(
                    document_uid=document_uid,
                    company_name=company,
                    fiscal_year=x["year"],
                    segment_name=x["name"],
                    revenue=x["revenue"],
                    growth_pct=x["growth_pct"],
                    source_page=x["page"],
                    period=x["period"],
                    currency=x["currency"],
                    metadata_json={"extraction_confidence": x["confidence"], "source_scale": x.get("scale", "base")},
                ))
            for x in risks:
                db.add(DocumentRisk(
                    document_uid=document_uid,
                    risk_title=x["title"],
                    risk_category=x["category"],
                    severity=x["severity"],
                    source_page=x["page"],
                    excerpt=x["excerpt"],
                ))
            db.add(DocumentQuality(
                document_uid=document_uid,
                pages=page_count,
                chunks=sum(1 for c in chunks if (c.metadata_json or {}).get("chunk_level") != "page_parent"),
                metric_count=len(metrics),
                segment_count=len(segments),
                risk_count=len(risks),
                years_json=years,
                warnings_json=warnings,
                completeness_score=completeness,
            ))
            db.commit()

        return {
            "company_name": company,
            "years": years,
            "metrics": len(metrics),
            "segments": len(segments),
            "risks": len(risks),
            "warnings": warnings,
            "completeness_score": completeness,
            "batches_processed": len(batches),
            "pages_processed": page_count,
        }


structured_extractor = StructuredFinancialExtractor()
