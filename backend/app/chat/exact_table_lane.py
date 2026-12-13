"""Exact answers from report tables stored as rows (MASTER RUN 4, 2.2).

When one of the user's own documents is in scope and the question asks for a ranking, top-N, total or growth, the
answer is calculated from `findoc_document_table_rows` instead of being written from passages: read-only, parameterised,
allow-listed columns, row limit and statement timeout (see `table_rows.load_rows`), with row-level security scoping the
read to the signed-in user. The card carries "EXACT · calculated from table rows", the page and the steps plus the safe
query, so the user can see how it was calculated. No model call is made.
"""
from __future__ import annotations

import re

from typing import Any, Optional

from app.services import table_rows


def asks(message: str) -> bool:
    from app.skills.chart_builder import asks_chart
    return table_rows.asks_exact(message) or asks_chart(message)


def build(message: str, document_uid: str, owner_sub: str) -> Optional[dict[str, Any]]:
    from app.db.init_db import table_available
    from app.db.session import SessionLocal
    if not (document_uid and owner_sub) or not table_available("findoc_document_table_rows"):
        return None
    with SessionLocal() as db:
        try:rows = table_rows.load_rows(db, owner_sub, document_uid,require_complete=True)
        except table_rows.IncompleteTable:
            if not _is_spreadsheet(db, document_uid, owner_sub) and not _COMPUTE.search(message or ''):
                # A long PDF report states its totals in text/tables: let the cited report answer instead.
                return None
            return {'ok':True,'answer':'This document exceeds the bounded exact-calculation row limit. I cannot give a complete total from a partial table. Please select a smaller sheet or table.',
                    'citations':[],'cards':[],'followups':[]}
        from sqlalchemy import select
        from app.db.models import DocumentRecord
        filename=db.scalar(select(DocumentRecord.filename).where(DocumentRecord.document_uid==document_uid,DocumentRecord.owner_sub==owner_sub)) or document_uid
        db.rollback()                                   # read-only transaction; nothing to keep
    if not rows:
        return None
    from app.skills import chart_builder
    if chart_builder.asks_chart(message):
        return _chart(message, rows, document_uid,filename=filename)
    res = table_rows.answer(message, rows)
    if not res:
        if any(row.get('source')=='spreadsheet' for row in rows):
            return {'ok':True,'answer':"That table metric was not found in this document's parsed tables. I have not substituted another column.",
                    'citations':[],'cards':[],'followups':[]}
        return None
    from app.services.source_locations import label as location_label
    locations=res.get('source_locations') or [{'table_id':res['table_id']}]
    citations=[{'citation_id':f'C{i}','source_type':'DOCUMENT','title':filename,'page_number':res['page'],
        'excerpt':res['table_title'],'document_id':document_uid,**loc} for i,loc in enumerate(locations,1)]
    unit = f" {res['unit']}" if res.get("unit") else ""
    lines = [res["headline"], ""]
    for r in res["rows"][:10]:
        val = table_rows._fmt(r["value"]) + unit
        extra = (f" ({r['growth']:+.1f}%)" if r.get("growth") is not None
                 else f" ({r['share']:.1f}%)" if r.get("share") is not None and res["kind"] != "sum" else "")
        lines.append(f"{(str(r['rank']) + '. ') if r.get('rank') else '- '}{r['label']}: {val}{extra}")
    lines.append("")
    for cite in citations:lines.append(f"Source: {filename}, {location_label(cite,res['page'])} [{cite['citation_id']}].")
    if res.get('source')=='image':lines.append('Values were read from an image; check them against the original.')
    card = {"type": "exact", "marker": "EXACT · calculated from table rows", "document_id": document_uid, **res,
            "citation_ids": [c['citation_id'] for c in citations]}
    return {"ok": True, "answer": "\n".join(lines), "citations": citations, "cards": [card],
            "followups": ["Show this as a chart", "What is the total?" if res["kind"] != "sum" else "Rank these rows"]}


def _chart(message: str, rows: list, document_uid: str,filename=None) -> Optional[dict[str, Any]]:
    """3.1: a chart from the stored rows through the governed chart-builder skill (values copied, never estimated)."""
    from app.skills import governed
    out = governed.invoke("chart-builder", agent="document_quality", question=message, rows=rows)
    spec = out.get("chart") if isinstance(out, dict) else None
    if not spec:
        return None
    src = spec["sources"][0]
    cid = 'C1'
    from app.services.source_locations import fields,label
    location=fields(src)
    where = label(location,src['page']) + (" (values read from a chart image)" if src.get("image") else "")
    unit = f" {spec['series'][0]['unit']}" if spec['series'][0].get('unit') else ""
    key = spec["series"][0]["key"]
    points = "; ".join(f"{r['label']}: {table_rows._fmt(r[key])}{unit}" for r in spec["rows"][:8] if r.get(key) is not None)
    answer = f"{spec['takeaway']}\n\nValues ({spec['series'][0]['name']}): {points}.\n\nChart: \"{spec['title']}\", {where} [{cid}]."
    if spec.get("missing"):
        # B-04: one short line, never a long list.
        missing = spec["missing"]
        answer += (f"\n\nNot shown (no number in the report): {missing[0]}" +
                   (f" and {len(missing) - 1} more." if len(missing) > 1 else "."))
    citation = {"citation_id": cid, "source_type": "DOCUMENT", "title": filename or spec["title"], "page_number": src["page"],
                "excerpt": spec.get("method"), "document_id": document_uid,**location}
    return {"ok": True, "answer": answer, "citations": [citation], "cards": [{**spec, "document_id": document_uid, "citation_ids": [cid]}],
            "followups": ["Rank these rows", "What is the total?"]}


_COMPUTE = re.compile(r"\b(?:sum|add up|average|mean|aggregate|calculate|compute|rank|top \d+)\b", re.I)


def _is_spreadsheet(db, document_uid: str, owner_sub: str) -> bool:
    """Totals of a partial spreadsheet are refused; a long PDF report is answered from its own text."""
    from sqlalchemy import select
    from app.db.models import DocumentRecord
    row = db.execute(select(DocumentRecord.filename, DocumentRecord.file_type).where(
        DocumentRecord.document_uid == document_uid, DocumentRecord.owner_sub == owner_sub)).first()
    if row is None:
        return True                                     # unknown: keep the conservative refusal
    name, kind = str(row[0] or '').lower(), str(row[1] or '').lower()
    return kind in {'xlsx', 'xls', 'csv', 'spreadsheet'} or name.endswith(('.xlsx', '.xls', '.csv'))
