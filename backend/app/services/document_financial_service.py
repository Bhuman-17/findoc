from __future__ import annotations

import math
import re
from typing import Any

from sqlalchemy import select

from app.db.models import DocumentMetric, DocumentSegment
from app.db.session import SessionLocal
from app.services.sql_service import SQLResult

ALIASES = {
    "adjusted ebitda": "Adjusted EBITDA",
    "ebitda": "EBITDA",
    "gross revenue": "Total Revenue",
    "total revenue": "Total Revenue",
    "revenue": "Total Revenue",
    "sales": "Total Revenue",
    "turnover": "Total Revenue",
    "profit after tax": "Net Income",
    "pat": "Net Income",
    "net profit": "Net Income",
    "net income": "Net Income",
    "gross profit": "Gross Profit",
    "operating profit": "Operating Income",
    "operating income": "Operating Income",
    "profit before tax": "Profit Before Tax",
    "pbt": "Profit Before Tax",
    "gross margin": "Gross Margin",
    "ebitda margin": "EBITDA Margin",
    "operating margin": "Operating Margin",
    "net margin": "Net Margin",
    "free cash flow": "Free Cash Flow",
    "fcf": "Free Cash Flow",
    "cash": "Cash and Cash Equivalents",
    "net debt": "Net Debt",
    "gross debt": "Gross Debt",
    "debt": "Total Debt",
    "current ratio": "Current Ratio",
    "debt to equity": "Debt to Equity",
    "dupont roe": "DuPont ROE",
    "roe": "ROE",
    "roa": "ROA",
    "asset turnover": "Asset Turnover",
    "equity multiplier": "Equity Multiplier",
    "interest coverage": "Interest Coverage",
    "fcf conversion": "FCF Conversion",
    "eps": "EPS",
    "capex": "Capital Expenditure",
    "capital expenditure": "Capital Expenditure",
    "operating cash flow": "Operating Cash Flow",
    "finance costs": "Finance Costs",
    "finance cost": "Finance Costs",
    "interest expense": "Interest Expense",
    "net debt to ebitda": "Net Debt to EBITDA",
    "revenue growth": "Revenue Growth",
    "adjusted ebit": "Adjusted EBIT",
    "ebit margin": "EBIT Margin",
    "ebit": "EBIT",
    "ebt": "EBT",
    "return on sales": "Return on Sales",
    "ros": "Return on Sales",
    "research and development": "Research & Development",
    "research & development": "Research & Development",
    "r&d intensity": "R&D Intensity",
    "r&d": "Research & Development",
    "capex intensity": "Capex Intensity",
}


def _years(query: str) -> list[int]:
    years = {int(x) for x in re.findall(r"\b(?:FY\s*)?(20\d{2})\b", query, re.I)}
    for short in re.findall(r"\bFY\s*'?([0-9]{2})\b", query, re.I):
        years.add(2000 + int(short))
    return sorted(years)


def _display_money(value: float, unit: str, source_display: str | None = None) -> str:
    if source_display:
        return source_display
    u = (unit or "").upper()
    if u == "INR":
        av = abs(value)
        if av >= 10_000_000:
            return f"₹{value / 10_000_000:,.2f} Cr"
        if av >= 100_000:
            return f"₹{value / 100_000:,.2f} Lakh"
        return f"₹{value:,.2f}"
    symbols = {"USD": "$", "EUR": "€", "GBP": "£", "JPY": "¥", "SGD": "S$"}
    symbol = symbols.get(u, f"{u} " if u and u not in {"%", "RATIO", "COUNT"} else "")
    av = abs(value)
    if av >= 1e12:
        return f"{symbol}{value / 1e12:.2f}T"
    if av >= 1e9:
        return f"{symbol}{value / 1e9:.2f}B"
    if av >= 1e6:
        return f"{symbol}{value / 1e6:.1f}M"
    if av >= 1e3:
        return f"{symbol}{value / 1e3:.1f}K"
    return f"{symbol}{value:,.2f}"


_SUB_PERIOD = re.compile(r"^\s*(Q[1-4]|H[12]|9M)\s*(?:FY)?\s*'?(\d{2}|\d{4})\s*$", re.I)


def _sub_period(label: str) -> tuple[str, int] | None:
    """'Q2 FY25' -> ('Q2', 2025); annual or unparseable labels -> None."""
    m = _SUB_PERIOD.match(str(label or "").replace("FY'", "FY"))
    if not m:
        return None
    year = int(m.group(2))
    return m.group(1).upper(), year + 2000 if year < 100 else year


def _sub_period_growth(document_uid: str, years: list[int] | None) -> dict | None:
    """v1.2 (B-10): growth for quarterly / half-year reports = same period, previous fiscal year (Q2 FY25 vs Q2 FY24).

    Calculated from two stored revenue cells of the same scope and unit; a printed growth percentage is
    never used as a substitute. Latest matching pair wins; requested years must include the current year.
    """
    with SessionLocal() as db:
        rows = list(db.scalars(select(DocumentMetric).where(DocumentMetric.document_uid == document_uid,
                                                             DocumentMetric.metric_name == "Total Revenue")).all())
    cells: dict[tuple, DocumentMetric] = {}
    for r in rows:
        sp = _sub_period(_period_label(r))
        if r.raw_value is None or sp is None or _segment_label(r):
            continue
        cells.setdefault((sp[0], sp[1], _scope_label(r), (r.unit or "").upper()), r)
    pairs = [(key, cells[(key[0], key[1] - 1, key[2], key[3])]) for key in cells
             if (key[0], key[1] - 1, key[2], key[3]) in cells and (not years or key[1] in years)]
    if not pairs:
        return None
    key, prev = max(pairs, key=lambda p: (p[0][1], p[0][2] == "consolidated", p[0][0]))
    cur = cells[key]
    if not prev.raw_value:
        return None
    return {"previous": prev, "current": cur, "value": (cur.raw_value - prev.raw_value) / abs(prev.raw_value) * 100}


def _period_label(row: DocumentMetric) -> str:
    md = row.metadata_json or {}
    return str(md.get("period") or (f"FY{row.fiscal_year}" if row.fiscal_year else "Unspecified period"))


def _scope_label(row: DocumentMetric) -> str:
    return str((row.metadata_json or {}).get("scope") or "consolidated").lower()


def _segment_label(row: DocumentMetric) -> str:
    return str((row.metadata_json or {}).get("segment") or "").strip()


def _norm_label(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", str(value or "").lower()).strip()


def _period_requested(query: str) -> tuple[str | None, list[int]]:
    q = query.lower()
    years = _years(query)
    for label, pats in (
        ("Q1", ("q1", "1q", "first quarter")),
        ("Q2", ("q2", "2q", "second quarter")),
        ("Q3", ("q3", "3q", "third quarter")),
        ("Q4", ("q4", "4q", "fourth quarter")),
        ("1H", ("1h", "h1", "first half", "half year")),
        ("2H", ("2h", "h2", "second half")),
        ("9M", ("9m", "nine months")),
    ):
        if any(p in q for p in pats):
            return label, years
    if "fy" in q or "full year" in q or "annual" in q:
        return "FY", years
    return None, years


def _period_match(label: str, period_kind: str | None, years: list[int]) -> bool:
    low = label.lower().replace(" ", "")
    if years and not any(str(y) in low or f"fy{str(y)[-2:]}" in low for y in years):
        return False
    if period_kind == "FY":
        return bool(re.fullmatch(r"fy20\d{2}", low))
    if period_kind:
        aliases = {
            "Q1": ("q1", "1q"), "Q2": ("q2", "2q"), "Q3": ("q3", "3q"), "Q4": ("q4", "4q"),
            "1H": ("1h", "h1", "6m"), "2H": ("2h", "h2"), "9M": ("9m",),
        }
        return any(token in low for token in aliases.get(period_kind, (period_kind.lower(),)))
    return True


class DocumentFinancialService:
    def _requested_metrics(self, q: str) -> list[str]:
        requested: list[str] = []
        for alias in sorted(ALIASES, key=len, reverse=True):
            if alias in q:
                # Prevent substring aliases from changing the requested financial concept.
                if alias == "ebit" and ("ebitda" in q or "adjusted ebit" in q):
                    continue
                if alias == "cash" and "cash flow" in q:
                    continue
                metric = ALIASES[alias]
                if metric not in requested:
                    requested.append(metric)
        # Natural-language calculation requests often ask for "R&D as a percentage of
        # revenue" rather than using the formal term "R&D intensity". Include the
        # deterministic derived metric explicitly so the answer contains the result.
        pct_of_revenue = any(x in q for x in ("percentage of revenue", "percent of revenue", "% of revenue", "as a percentage of revenue"))
        if pct_of_revenue and any(x in q for x in ("r&d", "research and development", "research & development")):
            if "R&D Intensity" not in requested: requested.append("R&D Intensity")
        if pct_of_revenue and any(x in q for x in ("capex", "capital expenditure")):
            if "Capex Intensity" not in requested: requested.append("Capex Intensity")
        if "profitability" in q or "profitable" in q:
            for metric in ("Gross Margin", "Operating Margin", "Net Margin", "EBITDA", "Operating Income", "Net Income"):
                if metric not in requested:
                    requested.append(metric)
        elif "margin" in q and not any("Margin" in x for x in requested):
            requested.extend(["Gross Margin", "Operating Margin", "EBITDA Margin", "Net Margin"])
        if "growth" in q and any(x in q for x in ("revenue", "sales", "turnover")):
            for metric in ("Total Revenue", "Revenue Growth"):
                if metric not in requested:
                    requested.append(metric)
        return requested

    def _filter_rows(self, rows: list[DocumentMetric], query: str) -> list[DocumentMetric]:
        period_kind, years = _period_requested(query)
        q = query.lower()
        q_norm = _norm_label(q)
        segment_names = sorted({_segment_label(r) for r in rows if _segment_label(r)}, key=len, reverse=True)
        named_segment = next((name for name in segment_names if _norm_label(name) and _norm_label(name) in q_norm), None)
        target_scope = (
            "standalone" if "standalone" in q else
            "consolidated" if "consolidated" in q or "group" in q else
            "segment" if "segment" in q or named_segment else None
        )
        out = [r for r in rows if _period_match(_period_label(r), period_kind, years)]
        if named_segment:
            scoped = [r for r in out if _scope_label(r) == "segment" and _norm_label(_segment_label(r)) == _norm_label(named_segment)]
            if scoped:
                out = scoped
        elif target_scope:
            scoped = [r for r in out if _scope_label(r) == target_scope]
            if scoped:
                out = scoped
        elif any(_scope_label(r) == "consolidated" for r in out):
            # Consolidated is the default only when it does not suppress a reported
            # company-level KPI. Provenance is more important than a generic derived scope.
            consolidated_keys = {(r.metric_name, _period_label(r)) for r in out if _scope_label(r) == "consolidated" and not r.is_derived}
            out = [r for r in out if _scope_label(r) == "consolidated" or (r.metric_name, _period_label(r)) not in consolidated_keys]

        # One source of truth per metric/period/scope/segment. Prefer Reported over
        # Derived, then the highest-confidence/latest extraction. This prevents the
        # answer ledger from showing both a management FCF and a simple OCF-capex proxy.
        best: dict[tuple[str,str,str,str], DocumentMetric] = {}
        for r in out:
            key=(r.metric_name, _period_label(r), _scope_label(r), _segment_label(r) or '')
            prior=best.get(key)
            if prior is None or (prior.is_derived and not r.is_derived) or ((prior.is_derived==r.is_derived) and (r.id or 0)>(prior.id or 0)):
                best[key]=r
        return list(best.values())

    def _cagr(self, query: str, rows: list[DocumentMetric]) -> SQLResult | None:
        if "cagr" not in query.lower() or len(rows) < 2:
            return None
        annual = [r for r in rows if re.fullmatch(r"FY20\d{2}", _period_label(r), re.I)]
        if len(annual) < 2:
            return None
        annual.sort(key=lambda r: r.fiscal_year or 0)
        years = _years(query)
        if len(years) >= 2:
            first = next((r for r in annual if r.fiscal_year == years[0]), None)
            last = next((r for r in annual if r.fiscal_year == years[-1]), None)
        else:
            first, last = annual[0], annual[-1]
        if not first or not last or not first.raw_value or first.raw_value <= 0 or not last.raw_value or not first.fiscal_year or not last.fiscal_year:
            return None
        n = last.fiscal_year - first.fiscal_year
        if n <= 0:
            return None
        value = (last.raw_value / first.raw_value) ** (1 / n) - 1
        pct = value * 100
        metric = first.metric_name
        formula = f"(({last.raw_value} / {first.raw_value}) ^ (1/{n}) - 1) × 100"
        evidence = [{
            "metric": f"{metric} CAGR",
            "raw_value": pct,
            "display_value": f"{pct:.2f}%",
            "unit": "%",
            "period": f"{_period_label(first)} to {_period_label(last)}",
            "source_type": "CALCULATOR",
            "source": "Extracted financial metrics",
            "formula": formula,
            "inputs": [
                f"{_period_label(first)} {metric}={_display_money(first.raw_value, first.unit, (first.metadata_json or {}).get('source_display'))}",
                f"{_period_label(last)} {metric}={_display_money(last.raw_value, last.unit, (last.metadata_json or {}).get('source_display'))}",
            ],
        }]
        return SQLResult("DETERMINISTIC CAGR over findoc_document_metrics", [{"metric": metric, "cagr_pct": pct, "start_year": first.fiscal_year, "end_year": last.fiscal_year}], evidence)

    def _ebitda_margin(self, document_uid: str, query: str, have: set) -> list[dict]:
        with SessionLocal() as db:
            rows = list(db.scalars(select(DocumentMetric).where(
                DocumentMetric.document_uid == document_uid,
                DocumentMetric.metric_name.in_(("EBITDA", "Total Revenue")))).all())
        rows = self._filter_rows(rows, query)
        by_period: dict[str, dict[str, DocumentMetric]] = {}
        for r in rows:
            by_period.setdefault(_period_label(r), {})[r.metric_name] = r
        out = []
        for period, pair in sorted(by_period.items()):
            e, rev = pair.get("EBITDA"), pair.get("Total Revenue")
            if period in have or not e or not rev or e.unit != rev.unit or not rev.raw_value:
                continue
            value = e.raw_value / rev.raw_value * 100
            out.append({"metric": "EBITDA Margin", "raw_value": value, "display_value": f"{value:.2f}%", "unit": "%",
                        "period": period, "source_type": "CALCULATOR", "document_id": document_uid,
                        "source_page": e.source_page or rev.source_page, "source": "Extracted financial metrics (calculated)",
                        "formula": f"{e.raw_value} / {rev.raw_value} * 100",
                        "inputs": [f"{period} EBITDA={_display_money(e.raw_value, e.unit)}",
                                   f"{period} Total Revenue={_display_money(rev.raw_value, rev.unit)}"]})
        return out

    def query(self, query: str, document_uid: str, fiscal_year: int | None = None) -> SQLResult:
        q = query.lower()
        years = _years(query)
        requested_metrics = self._requested_metrics(q)
        segment_context = "segment" in q or "business mix" in q or "business segment" in q
        segment_revenue_only = not requested_metrics or set(requested_metrics).issubset({"Total Revenue", "Revenue Growth"})
        with SessionLocal() as db:
            if segment_context and segment_revenue_only:
                seg_stmt = select(DocumentSegment).where(DocumentSegment.document_uid == document_uid)
                if years:
                    seg_stmt = seg_stmt.where(DocumentSegment.fiscal_year.in_(years))
                elif fiscal_year:
                    seg_stmt = seg_stmt.where(DocumentSegment.fiscal_year == fiscal_year)
                segs = list(db.scalars(seg_stmt.order_by(DocumentSegment.fiscal_year, DocumentSegment.revenue.desc())).all())
                period_kind, requested_years = _period_requested(query)
                if period_kind or requested_years:
                    filtered = [x for x in segs if _period_match(x.period or (f"FY{x.fiscal_year}" if x.fiscal_year else ""), period_kind, requested_years)]
                    if filtered:
                        segs = filtered
                # Old databases may have segment rows created before native currency/period
                # columns existed. Fall back to the matching report revenue currency only then.
                rev_rows = list(db.scalars(select(DocumentMetric).where(
                    DocumentMetric.document_uid == document_uid,
                    DocumentMetric.metric_name == "Total Revenue",
                )).all())
                currency_by_year: dict[int | None, str] = {}
                for r in rev_rows:
                    if r.fiscal_year not in currency_by_year and r.unit not in {"%", "ratio", "count"}:
                        currency_by_year[r.fiscal_year] = r.unit
                def seg_currency(x: DocumentSegment) -> str:
                    return x.currency if x.currency and x.currency != "other" else currency_by_year.get(x.fiscal_year, "other")
                data = [{
                    "fiscal_year": x.fiscal_year, "period": x.period or (f"FY{x.fiscal_year}" if x.fiscal_year else None),
                    "segment_name": x.segment_name, "revenue": x.revenue, "growth_pct": x.growth_pct, "unit": seg_currency(x),
                    "source_page": x.source_page,
                } for x in segs]
                ev = [{
                    "metric": x.segment_name,
                    "raw_value": x.revenue,
                    "display_value": _display_money(x.revenue, seg_currency(x)),
                    "unit": seg_currency(x),
                    "period": x.period or (f"FY{x.fiscal_year}" if x.fiscal_year else None),
                    "source_type": "SQL",
                    "document_id": document_uid, "source_page": x.source_page,
                    "source": f"Extracted segment data · page {x.source_page}" if x.source_page else "Extracted segment data",
                    "formula": None,
                    "inputs": [],
                } for x in segs]
                if any(x in q for x in ("percentage", "percent", "share of", "what share")) and segs:
                    same_unit = {seg_currency(x) for x in segs}
                    total = sum(float(x.revenue or 0) for x in segs)
                    if len(same_unit) == 1 and total > 0:
                        leader = max(segs, key=lambda x: float(x.revenue or 0))
                        share = float(leader.revenue or 0) / total * 100
                        ev.append({
                            "metric": f"{leader.segment_name} share of displayed segment revenue",
                            "raw_value": share, "display_value": f"{share:.2f}%", "unit": "%",
                            "period": leader.period or (f"FY{leader.fiscal_year}" if leader.fiscal_year else None),
                            "source_type": "CALCULATOR", "source": "Extracted segment data",
                            "formula": f"{leader.segment_name} revenue / sum of displayed segment revenue × 100",
                            "inputs": [f"{leader.segment_name}={leader.revenue}", f"Displayed total={total}"],
                        })
                return SQLResult("SELECT ... FROM findoc_document_segments WHERE document_uid=:document_uid", data, ev)

            metrics = requested_metrics
            stmt = select(DocumentMetric).where(DocumentMetric.document_uid == document_uid)
            if metrics:
                stmt = stmt.where(DocumentMetric.metric_name.in_(metrics))
            # Do not pre-filter fiscal year for quarter labels until metadata period is inspected.
            if fiscal_year and not years:
                stmt = stmt.where(DocumentMetric.fiscal_year == fiscal_year)
            rows = list(db.scalars(stmt.order_by(DocumentMetric.fiscal_year, DocumentMetric.metric_name, DocumentMetric.id)).all())

        rows = self._filter_rows(rows, query)
        cagr = self._cagr(query, rows)
        if cagr:
            return cagr

        data = []
        ev = []
        limitations = []
        for x in rows:
            md: dict[str, Any] = x.metadata_json or {}
            period = _period_label(x)
            display = (
                f"{x.raw_value:.2f}%" if x.unit == "%" else
                f"{x.raw_value:.3f}x" if x.unit == "ratio" else
                _display_money(x.raw_value, x.unit, None if x.is_derived else md.get("source_display"))
            )
            data.append({
                "fiscal_year": x.fiscal_year,
                "period": period,
                "scope": md.get("scope"),
                "segment": md.get("segment"),
                "metric_name": x.metric_name,
                "raw_value": x.raw_value,
                "unit": x.unit,
                "source_display": md.get("source_display"),
                "source_page": x.source_page,
                "formula": x.formula,
                "is_derived": x.is_derived,
            })
            ev.append({
                "metric": x.metric_name,
                "raw_value": x.raw_value,
                "display_value": display,
                "unit": x.unit,
                "scale": md.get("source_scale"),
                "period": period,
                "source_type": "CALCULATOR" if x.is_derived else "SQL",
                "document_id": document_uid, "source_page": x.source_page,
                "source": f"Extracted financial metrics · page {x.source_page}" if x.source_page else "Extracted financial metrics",
                "formula": x.formula,
                "inputs": [],
            })

        # v1.2 (fix 3): EBITDA margin for reports ingested before it was a derived metric: EBITDA / Total Revenue x 100
        # for the same period and unit, calculated here from the stored rows. A reported EBITDA margin always wins.
        if "EBITDA Margin" in requested_metrics:
            ev.extend(self._ebitda_margin(document_uid, query, {e["period"] for e in ev if e["metric"] == "EBITDA Margin"}))

        # Growth is calculated by the same governed series resolver used by artifacts.
        # A reported percentage alone is not a substitute for the requested arithmetic.
        if "Revenue Growth" in requested_metrics and "growth" in q:
            from app.finance.resolver import resolve_metric_series, growth_pct
            target_years = years if len(years) >= 2 else ([years[0]-1, years[0]] if years else None)
            if not target_years and fiscal_year:
                target_years = [fiscal_year-1, fiscal_year]
            with SessionLocal() as calc_db:
                series = resolve_metric_series(calc_db, document_uid, 'revenue', target_years)
            if len(series) >= 2 and (not target_years or set(target_years).issubset({r['year'] for r in series})):
                previous, current = series[0], series[-1]
                value = float(growth_pct(previous['value'], current['value']))
                ev = [e for e in ev if e['metric'] != 'Revenue Growth']
                for record in (previous, current):
                    if not any(e['metric']=='Total Revenue' and e['period']==record['period'] for e in ev):
                        ev.append({'metric':'Total Revenue','raw_value':record['value'],
                            'display_value':_display_money(record['value'], record['unit'], record.get('originalDisplay')),
                            'unit':record['unit'],'period':record['period'],'source_type':'DOCUMENT_TABLE' if record['evidence'][0].get('recovery') else 'SQL',
                            'source':f"Explicit comparative revenue table page {record['evidence'][0]['page']}" if record['evidence'][0].get('recovery') else f"Extracted financial metrics · page {record['evidence'][0]['page']}",
                            'source_chunk_id':record['evidence'][0].get('chunkId'),
                            'document_id':document_uid,'source_page':record['evidence'][0]['page'],
                            'formula':None,'inputs':[]})
                        data.append({'fiscal_year':record['year'],'period':record['period'],
                            'metric_name':'Total Revenue','raw_value':record['value'],'unit':record['unit'],
                            'source_page':record['evidence'][0]['page'],'scope':record['scope'],'is_derived':False})
                ev.append({'metric':'Revenue Growth','raw_value':value,'display_value':f'{value:.2f}%',
                    'unit':'%','period':f"{previous['period']} to {current['period']}",
                    'source_type':'CALCULATOR','source':'Governed annual revenue observations',
                    'document_id':document_uid,'source_page':current['evidence'][0]['page'],
                    'formula':f"({current['value']} - {previous['value']}) / abs({previous['value']}) * 100",
                    'inputs':[f"{r['period']} revenue={r['value']} {r['unit']}" for r in (previous,current)]})

            elif (sub := _sub_period_growth(document_uid, target_years)) is not None:
                ev = [e for e in ev if e['metric'] != 'Revenue Growth']
                prev, cur = sub['previous'], sub['current']
                for row in (prev, cur):
                    if not any(e['metric'] == 'Total Revenue' and e['period'] == _period_label(row) for e in ev):
                        ev.append({'metric': 'Total Revenue', 'raw_value': row.raw_value, 'unit': row.unit, 'period': _period_label(row),
                                   'display_value': _display_money(row.raw_value, row.unit, (row.metadata_json or {}).get('source_display')),
                                   'scale': (row.metadata_json or {}).get('source_scale'), 'source_type': 'SQL',
                                   'source': f"Extracted financial metrics · page {row.source_page}", 'document_id': document_uid,
                                   'source_page': row.source_page, 'formula': None, 'inputs': []})
                ev.append({'metric': 'Revenue Growth', 'raw_value': sub['value'], 'display_value': f"{sub['value']:.2f}%", 'unit': '%',
                           'period': f"{_period_label(prev)} to {_period_label(cur)}", 'source_type': 'CALCULATOR',
                           'source': 'Same period, previous fiscal year (stored revenue cells)', 'document_id': document_uid,
                           'source_page': cur.source_page, 'formula': f"({cur.raw_value} - {prev.raw_value}) / abs({prev.raw_value}) * 100",
                           'inputs': [f"{_period_label(r)} revenue={r.raw_value} {r.unit}" for r in (prev, cur)]})
            else:
                ev = [e for e in ev if e['metric'] != 'Revenue Growth']
                limitations.append('Cannot calculate revenue growth: compatible reported revenue inputs are missing for one or more requested fiscal periods. A reported growth percentage is not a substitute for the requested calculation.')

        return SQLResult("SELECT ... FROM findoc_document_metrics WHERE document_uid=:document_uid", data, ev, limitations=limitations)


document_financial = DocumentFinancialService()
