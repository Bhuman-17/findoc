"""Report tables stored as rows (MASTER RUN 4, 2.2): exact rankings, top-N, totals and growth from the document itself.

Ingestion: every Markdown table in the parsed pages (LlamaParse tables, OCR tables, values read from chart images)
becomes rows in findoc_document_table_rows with its headers, cells, normalised numbers, unit, period and page.
Queries: read-only, parameterised SELECTs of allow-listed columns, a row limit and a statement timeout; the owner
filter is in every query and forced row-level security on the table scopes rows to the signed-in user as well.
Answers: the arithmetic (sort, sum, share, growth) is done here in code, never by a model; the answer carries the steps
in plain English and the exact query text so "Show how it was calculated" can display them.
"""
from __future__ import annotations

import re
from typing import Any, Optional

from sqlalchemy import delete, text

ROW_LIMIT = 500
STATEMENT_TIMEOUT_MS = 3000
ALLOWED_COLUMNS = ("table_id", "table_title", "page", "row_index", "label", "headers_json", "cells_json", "numbers_json", "unit", "period", "source")

_SEP = re.compile(r"^\s*\|?\s*:?-+:?\s*(\|\s*:?-+:?\s*)+\|?\s*$")   # "|---|" and LlamaParse compact "|-|"
_NUM = re.compile(r"^\(?[-−–]?\s*(?:₹|rs\.?|inr|\$|usd)?\s*[-−–]?\s*\d[\d,]*(?:\.\d+)?\s*%?\)?\s*(?:cr|crore|crores|bn|mn|lakh|x)?\.?$", re.I)
_UNIT_HINTS = [(re.compile(r"(₹|rs\.?|inr)\s*(in\s*)?(cr|crore)", re.I), "₹ cr"), (re.compile(r"\bcrore\b|\bcr\b", re.I), "₹ cr"),
               (re.compile(r"(₹|rs\.?|inr)\s*(in\s*)?(lakh|lac)", re.I), "₹ lakh"), (re.compile(r"\bmillion\b|\bmn\b", re.I), "mn"),
               (re.compile(r"\bbillion\b|\bbn\b", re.I), "bn"), (re.compile(r"%|percent", re.I), "%"),
               (re.compile(r'₹|\binr\b',re.I),'INR'),(re.compile(r'\busd\b',re.I),'USD')]
_PERIOD = re.compile(r"\b(Q[1-4]\s?FY\s?'?\d{2,4}|FY\s?'?\d{2,4}|H[12]\s?FY\s?'?\d{2,4}|20\d{2}(?:-\d{2})?)\b", re.I)


def number(cell: str) -> Optional[float]:
    """'1,234.5' → 1234.5 · '(12.0)' → -12.0 · '−3%' → -3.0 · '₹5,349 cr' → 5349.0 · text → None."""
    s = str(cell or "").strip().replace("−", "-").replace("–", "-")
    if not s or not _NUM.match(s):
        return None
    bare = re.sub(r"(?i)₹|rs\.?|inr|usd|\$", "", s).strip()
    neg = (bare.startswith("(") and bare.endswith(")")) or bare.lstrip("(").strip().startswith("-")
    digits = re.sub(r"[^\d.]", "", s)
    if not digits or digits.count(".") > 1:
        return None
    v = float(digits)
    return -v if neg else v


def _cells(line: str) -> list[str]:
    line = line.strip()
    if line.startswith("|"):
        line = line[1:]
    if line.endswith("|"):
        line = line[:-1]
    return [c.strip().strip("*").strip() for c in line.split("|")]


def _unit(*texts: str) -> Optional[str]:
    blob = " ".join(t for t in texts if t)
    for pattern, unit in _UNIT_HINTS:
        if pattern.search(blob):
            return unit
    return None


def extract_tables(pages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Markdown tables with a title (nearest heading/line above), headers, rows, unit, period and page."""
    out = []
    for p in pages:
        if p.get('source_kind')=='spreadsheet' and p.get('table_headers'):
            headers=p['table_headers'];title=f"Sheet: {p['sheet_name']}; rows {p['row_start']}-{p['row_end']}"
            out.append({'table_id':p['table_id'],'title':title,'page':None,'headers':headers,'rows':p['table_cells'],
                'source':'spreadsheet','row_start':p['row_start'],'unit':_unit(title,' '.join(headers)),'period':None})
            continue
        lines = str(p.get("text") or "").splitlines()
        page = p.get("page_number")
        source = 'image' if p.get('source_kind')=='image' else "chart_image" if p.get("content_type") == "chart_image_values" else "table"
        i = 1
        while i < len(lines):
            if not (_SEP.match(lines[i]) and "|" in lines[i - 1]):
                i += 1
                continue
            headers = _cells(lines[i - 1])
            title = ""
            for back in range(i - 2, max(-1, i - 6), -1):
                cand = lines[back].strip().lstrip("#").strip()
                if cand and "|" not in cand:
                    title = cand.replace("Chart:", "").strip()[:300]
                    break
            rows, j = [], i + 1
            while j < len(lines) and "|" in lines[j] and lines[j].strip():
                cells = _cells(lines[j])
                if any(c for c in cells):
                    rows.append(cells + [""] * (len(headers) - len(cells)))
                j += 1
            if rows:
                period = _PERIOD.search(" ".join(headers) + " " + title)
                out.append({"table_id": f"p{page or 0}-t{len([t for t in out if t['page'] == page]) + 1}", "title": title or f"Table on page {page}",
                            "page": page, "headers": headers, "rows": rows, "source": source,
                            "unit": _unit(title) or _unit(" ".join(headers)), "period": period.group(1) if period else None})
            i = j
    return out


def _chart_rows(t: dict[str, Any]) -> list[dict[str, Any]]:
    """Chart-image tables come as series | category | value | unit: one stored row per category, value under its series."""
    h = [x.lower() for x in t["headers"]]
    if not ({"series", "value"} <= set(h) and any("category" in x or "period" in x for x in h)):
        return []
    si, vi = h.index("series"), h.index("value")
    ci = next(k for k, x in enumerate(h) if "category" in x or "period" in x)
    ui = h.index("unit") if "unit" in h else None
    by_cat: dict[str, dict[str, Any]] = {}
    for r in t["rows"]:
        v = number(r[vi]) if vi < len(r) else None
        if v is None:
            continue                                    # "not printed" values are never invented
        cat = r[ci]
        row = by_cat.setdefault(cat, {"label": cat, "numbers": {}, "unit": (r[ui] if ui is not None and ui < len(r) else None) or t["unit"]})
        row["numbers"][r[si] or "Value"] = v
    return list(by_cat.values())


def rows_for(document_uid: str, owner_sub: str, tables: list[dict[str, Any]]) -> list[dict[str, Any]]:
    out = []
    for t in tables:
        chart = _chart_rows(t) if t["source"] == "chart_image" else []
        if chart:
            for k, r in enumerate(chart):
                out.append({"owner_sub": owner_sub, "document_uid": document_uid, "table_id": t["table_id"], "table_title": t["title"],
                            "page": t["page"], "row_index": k, "label": r["label"][:300], "headers_json": ["Label", *r["numbers"].keys()],
                            "cells_json": [r["label"], *map(str, r["numbers"].values())], "numbers_json": r["numbers"],
                            "unit": (r["unit"] or "")[:40] or None, "period": t["period"], "source": "chart_image"})
            continue
        for k, cells in enumerate(t["rows"]):
            cells=list(map(lambda cell:str(cell) if cell is not None else '',cells))
            nums = {t["headers"][c] or f"Column {c + 1}": number(v) for c, v in enumerate(cells[1:], start=1) if c < len(t["headers"]) and number(v) is not None}
            out.append({"owner_sub": owner_sub, "document_uid": document_uid, "table_id": t["table_id"], "table_title": t["title"],
                        "page": t["page"], "row_index": k+t.get('row_start',0), "label": (cells[0] if cells else "")[:300], "headers_json": t["headers"],
                        "cells_json": cells, "numbers_json": nums, "unit": t["unit"], "period": t["period"], "source": t["source"]})
    return _dedupe(out)


def _dedupe(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The same table read twice on a page (LlamaParse's markdown and the vision reading of the chart image) is stored
    once: tables with the same page and the same label -> values are duplicates; the first one is kept."""
    seen, keep = set(), set()
    by_table: dict[str, list[dict[str, Any]]] = {}
    for r in rows:
        by_table.setdefault(r["table_id"], []).append(r)
    for tid, trows in by_table.items():
        sig = (trows[0]["page"],trows[0]['table_title'] if trows[0]['source']=='spreadsheet' else None,
               frozenset((r["label"].strip().lower(), tuple(sorted(v for v in r["numbers_json"].values()))) for r in trows))
        if sig not in seen:
            seen.add(sig)
            keep.add(tid)
    return [r for r in rows if r["table_id"] in keep]


def store(db, document_uid: str, owner_sub: str, pages: list[dict[str, Any]]) -> int:
    """Replace this document's rows (same session as the chunks). Returns the number of rows stored."""
    from app.db.models import DocumentTableRow
    db.execute(delete(DocumentTableRow).where(DocumentTableRow.document_uid == document_uid, DocumentTableRow.owner_sub == owner_sub))
    rows = rows_for(document_uid, owner_sub, extract_tables(pages))
    for r in rows:
        db.add(DocumentTableRow(**r))
    return len(rows)


# ------------------------------------------------------------------ guarded reads ------------------------------------

SAFE_QUERY = ("SELECT table_id, table_title, page, row_index, label, headers_json, cells_json, numbers_json, unit, period, source "
              "FROM findoc_document_table_rows WHERE owner_sub = :owner AND document_uid = :document ORDER BY table_id, row_index LIMIT :limit")


class IncompleteTable(ValueError):
    pass


def load_rows(db, owner_sub: str, document_uid: str, *, require_complete=False) -> list[dict[str, Any]]:
    """Read-only, parameterised, allow-listed columns, row limit, statement timeout (RLS also scopes to the user)."""
    if db.bind.dialect.name == "postgresql":
        db.execute(text(f"SET LOCAL statement_timeout = '{int(STATEMENT_TIMEOUT_MS)}ms'"))
        db.execute(text("SET LOCAL transaction_read_only = on"))
    res = db.execute(text(SAFE_QUERY), {"owner": owner_sub, "document": document_uid, "limit": ROW_LIMIT+int(require_complete)}).mappings().all()
    if require_complete and len(res)>ROW_LIMIT:raise IncompleteTable('Exact calculation exceeds the bounded table-row limit')
    out = []
    for r in res:
        row = {k: r[k] for k in ALLOWED_COLUMNS}
        for k in ("headers_json", "cells_json", "numbers_json"):
            if isinstance(row[k], str):
                import json
                row[k] = json.loads(row[k])
        out.append(row)
    return out


def tables_summary(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    seen: dict[str, dict[str, Any]] = {}
    for r in rows:
        t = seen.setdefault(r["table_id"], {"table_id": r["table_id"], "title": r["table_title"], "page": r["page"], "rows": 0,
                                            "source": r["source"], "columns": [c for c in (r["headers_json"] or [])[1:] if c]})
        t["rows"] += 1
    return list(seen.values())


# ------------------------------------------------------------------ exact answers ------------------------------------

_RANK = re.compile(r"\b(rank|ranking|top\s*\d*|largest|biggest|highest|smallest|lowest|bottom\s*\d*|order|sort|which\s+\w+\s+(?:is|was)\s+(?:the\s+)?(?:largest|biggest|highest|smallest))\b", re.I)
_SUM = re.compile(r"\b(total|sum|add up|altogether|combined)\b", re.I)
_GROWTH = re.compile(r"\b(grew|growth|grow|fastest|increase|change)\b", re.I)
_TOPN = re.compile(r"\b(?:top|bottom)\s*(\d{1,2})\b", re.I)
_WORD = re.compile(r"[a-z]{3,}")
_STOP = {"the", "and", "for", "by", "rank", "show", "which", "what", "with", "from", "this", "that", "report", "document", "sheet", "rows", "table", "were", "was", "are", "top",
         "largest", "biggest", "highest", "smallest", "lowest", "total", "sum", "grew", "growth", "fastest", "give", "list", "order", "sort", "all"}


def asks_exact(question: str) -> bool:
    return bool(_RANK.search(question or "") or _SUM.search(question or "") or re.search(r'\bcompare\b',question or '',re.I) or (_GROWTH.search(question or "") and re.search(r"\bwhich\b|\brank|fastest", question or "", re.I)))


def _words(s: str) -> set[str]:
    return {w.rstrip("s") for w in _WORD.findall(str(s or "").lower())} - _STOP


def _pick(question: str, rows: list[dict[str, Any]]) -> Optional[tuple[str, list[dict[str, Any]]]]:
    q = _words(question)
    best, best_score = None, 0.0
    for t in tables_summary(rows):
        trows = [r for r in rows if r["table_id"] == t["table_id"]]
        if not trows or not any(r["numbers_json"] for r in trows):
            continue
        hay = _words(t["title"]) | _words(" ".join(t["columns"]))
        labels = _words(" ".join(r["label"] for r in trows))
        score = 2 * len(q & hay) + len(q & labels) + (0.5 if t["source"] == "table" else 0)
        if score > best_score:
            best, best_score = (t["table_id"], trows), score
    return best if best_score >= 1 else None


def _column(question: str, trows: list[dict[str, Any]]) -> Optional[str]:
    if not trows:return None
    cols = [c for c in (trows[0]["headers_json"] or [])[1:] if c and any(c in (r["numbers_json"] or {}) for r in trows)]
    if not cols:
        cols = list(dict.fromkeys(k for r in trows for k in (r["numbers_json"] or {})))
    if not cols:
        return None
    q = _words(question)
    scored = sorted(cols, key=lambda c: -len(q & _words(c)))
    wanted=set(re.findall(r'\b(?:revenue|sales|profit|income|debt|cash|ebitda|assets?|liabilities|expenses?|costs?|margins?|nav|returns?|dividends?|quantit(?:y|ies)|units?)\b',question,re.I))
    specified=re.search(r'\b(?:sum|total|compare)(?:\s+of)?\s+(?:the\s+)?(.+?)(?=\s+(?:in|on|from|across|for|between)\b|[?.]|$)|\bby\s+(.+?)(?=\s+(?:in|on|from)\b|[?.]|$)',question,re.I)
    requested=_words(' '.join(wanted))
    if specified:requested|=_words(specified[1] or specified[2])-{'value','number','metric','row','table','document','sheet','those','these','their','both','all','each'}
    if requested-(_words(' '.join(cols))|_words(trows[0].get('table_title',''))):return None
    return scored[0] if q & _words(scored[0]) else cols[0]


_TOTAL_ROW = re.compile(r"^\s*(total|grand total|sub[- ]?total|overall|consolidated)\b", re.I)


def _sheet_rows(question,rows):
    """Group all blocks of a sheet before arithmetic; identical sheets remain distinct."""
    from app.services.source_locations import row_fields
    sheets={}
    ordinary=[]
    for row in rows:
        loc=row_fields(row)
        if loc.get('sheet_name'):sheets.setdefault(loc['sheet_name'],[]).append(row)
        else:ordinary.append(row)
    named=[name for name in sheets if re.search(r'(?<!\w)'+re.escape(name)+r'(?!\w)',question,re.I)]
    chosen=named or list(sheets)
    across=bool(re.search(r'\b(?:all|both|across|between)\b.*\bsheets?\b|\bworkbook\b',question,re.I)) or len(named)>1
    if across and len(chosen)>1:
        columns=[_column(question,sheets[name]) for name in chosen]
        units=[_unit(column or '') or sheets[name][0].get('unit') for name,column in zip(chosen,columns)]
        if any(column is None for column in columns) or len(set(columns))>1 or len(set(units))>1:return [],[]
    compare=across and bool(re.search(r'\bcompare\b',question,re.I))
    out=[];sources=[]
    for index,name in enumerate(chosen):
        group=sheets[name];first=min(r['row_index'] for r in group);last=max(r['row_index'] for r in group)
        title=f'Sheet: {name}; rows {first}-{last}'
        loc={'source_kind':'spreadsheet','sheet_name':name,'row_start':first,'row_end':last,'table_id':group[0]['table_id']}
        sources.append(loc)
        if compare:
            col=_column(question,group)
            if not col:continue
            detail=[r for r in group if not _TOTAL_ROW.match(r['label'] or '')] or group
            values=[r['numbers_json'][col] for r in detail if col in r['numbers_json']]
            out.append({**group[0],'label':name,'numbers_json':{col:sum(values)},'table_id':'workbook','table_title':'Workbook sheet totals','_source_locations':[loc]})
        else:
            selected=([r for r in group if not _TOTAL_ROW.match(r['label'] or '')] or group) if across else group
            out.extend({**r,'table_id':'workbook' if across else f'sheet-{index}',
                'table_title':'Workbook sheets' if across else title,'label':(name+' / '+r['label']) if across else r['label'],
                '_source_locations':[loc]} for r in selected)
    return ordinary+out,sources


# B-03 (v1.1): "What share of revenue comes from the top 5 customers?" ranked a KPI table (Gross Margin 44 +
# Operating Margin 16 + EPS 5.18) because "top 5" looked like a ranking. Two general guards:
# 1) the thing the question is about (customers, segments, products...) must be in the chosen table;
# 2) rows whose values have different kinds of unit (percentages, per-share amounts, money) are never added or ranked together.
_SUBJECTS = {"customer", "client", "segment", "product", "region", "geography", "country", "business", "division", "brand",
             "subsidiary", "subsidiarie", "plant", "channel", "category", "categorie", "holding", "sector", "fund", "scheme",
             "employee", "supplier", "store", "vertical", "market", "geographie", "unit"}
_RATIO_LABEL = re.compile(r"%|\bmargins?\b|\bratio\b|\beps\b|per share|\bgrowth\b|\byield\b|\breturn on\b|\broe\b|\broce\b|\bbps\b|\bx\b|\btimes\b", re.I)


def _unit_kind(row: dict[str, Any], col: str) -> str:
    label = str(row.get("label") or "")
    if re.search(r"\beps\b|per share", label, re.I):
        return "per_share"
    if _RATIO_LABEL.search(label) or "%" in str(col or ""):
        return "ratio"
    return "amount"


def _subject_missing(question: str, trows: list[dict[str, Any]]) -> bool:
    wanted = _words(question) & _SUBJECTS
    if not wanted:
        return False
    hay = _words(trows[0].get("table_title") or "") | _words(" ".join(trows[0].get("headers_json") or [])) \
        | _words(" ".join(str(r.get("label") or "") for r in trows))
    return not (wanted & hay)


def answer(question: str, rows: list[dict[str, Any]]) -> Optional[dict[str, Any]]:
    """Exact rank / top-N / sum / growth from stored rows; None when no table fits the question."""
    rows,sheet_sources=_sheet_rows(question,rows)
    picked = _pick(question, rows)
    if not picked:
        return None
    table_id, trows = picked
    if _subject_missing(question, trows):
        return None                       # the table is about something else: the cited report answers instead
    data = [r for r in trows if not _TOTAL_ROW.match(r["label"] or "")] or list(trows) # A lone reported total remains usable.
    col = _column(question, data)
    if not col:
        return None
    vals = [(r, (r["numbers_json"] or {}).get(col)) for r in data]
    vals = [(r, v) for r, v in vals if isinstance(v, (int, float))]
    if not vals:
        return None
    if len({_unit_kind(r, col) for r, _ in vals}) > 1:
        return None                       # mixed units (e.g. margin % + EPS): never added, shared or ranked together
    t0 = data[0]
    unit, page = _unit(col) or t0.get("unit"), t0.get("page")
    title = t0.get("table_title") or f"Table on page {page}"
    total = sum(v for _, v in vals)
    from app.services.source_locations import row_fields,label as location_label
    locations=[]
    for row in trows:
        for loc in row.get('_source_locations') or [row_fields(row)]:
            if loc not in locations:locations.append(loc)
    where='; '.join(location_label(loc,page) for loc in locations)
    steps = [f"Read the table \"{title}\", {where}: {len(vals)} rows with a value for \"{col}\"."]
    kind = "sum" if _SUM.search(question) and not _RANK.search(question) else "rank"
    growth_cols = None
    if _GROWTH.search(question):
        nums = [c for c in (t0["headers_json"] or [])[1:] if c and all(isinstance((r["numbers_json"] or {}).get(c), (int, float)) for r, _ in vals)]
        if len(nums) >= 2:
            growth_cols = (nums[1], nums[0]) if _later(nums[0], nums[1]) else (nums[0], nums[1])   # (old, new)
            kind = "growth"
    if kind == "sum":
        steps.append(f"Added the {len(vals)} values: {' + '.join(_fmt(v) for _, v in vals)} = {_fmt(total)}{' ' + unit if unit else ''}.")
        result = [{"rank": None, "label": r["label"], "value": v, "share": (v / total * 100) if total else None} for r, v in vals]
        headline = f"The total of \"{col}\" is {_fmt(total)}{' ' + unit if unit else ''} across {len(vals)} rows."
    elif kind == "growth":
        old, new = growth_cols
        result = []
        for r, _ in vals:
            a, b = r["numbers_json"][old], r["numbers_json"][new]
            g = ((b - a) / abs(a) * 100) if a else None
            result.append({"label": r["label"], "value": b, "previous": a, "growth": g})
        result.sort(key=lambda x: (x["growth"] is None, -(x["growth"] or 0)))
        for k, x in enumerate(result, 1):
            x["rank"] = k
        steps.append(f"Growth for each row = ({new} − {old}) ÷ {old} × 100.")
        steps.append("Sorted from the fastest to the slowest growth.")
        top = result[0]
        headline = (f"{top['label']} grew fastest: {_fmt(top['previous'])} → {_fmt(top['value'])}{' ' + unit if unit else ''} "
                    f"({top['growth']:+.1f}%)." if top["growth"] is not None else "Growth could not be calculated for these rows.")
    else:
        low = re.search(r"\b(smallest|lowest|bottom)\b", question, re.I)
        ordered = sorted(vals, key=lambda x: x[1], reverse=not low)
        n = _TOPN.search(question)
        if n:
            ordered = ordered[: int(n.group(1))]
        result = [{"rank": k, "label": r["label"], "value": v, "share": (v / total * 100) if total else None} for k, (r, v) in enumerate(ordered, 1)]
        steps.append(f"Sorted the rows by \"{col}\" from {'lowest' if low else 'highest'} to {'highest' if low else 'lowest'}"
                     + (f" and kept the {'bottom' if low else 'top'} {n.group(1)}." if n else "."))
        steps.append(f"Share of total = value ÷ {_fmt(total)} × 100.")
        first = result[0]
        rest = ", ".join(x["label"] for x in result[1:3])
        headline = (f"{first['label']} is the {'smallest' if low else 'largest'} at {_fmt(first['value'])}{' ' + unit if unit else ''}"
                    + (f" ({first['share']:.1f}% of the total)" if first["share"] is not None else "") + (f", followed by {rest}." if rest else "."))
    return {"kind": kind, "table_id": table_id, "table_title": title, "page": page, "column": col, "unit": unit, "rows": result,
            "headline": headline, "steps": steps, "query": SAFE_QUERY, "source": t0.get("source"),'source_locations':locations}


def _later(a: str, b: str) -> bool:
    """True when header a is the later period (e.g. 'Q1 FY27' vs 'Q1 FY26')."""
    ya, yb = re.findall(r"\d{2,4}", a), re.findall(r"\d{2,4}", b)
    return bool(ya and yb) and int(ya[-1][-2:]) > int(yb[-1][-2:])


def _fmt(v) -> str:
    if v is None:
        return "—"
    return f"{v:,.2f}".rstrip("0").rstrip(".") if abs(v) < 100 else f"{v:,.0f}" if float(v).is_integer() else f"{v:,.1f}"
