"""Narrow, read-only recovery of omitted comparative revenue columns.

Only explicit annual markdown tables with currency/scale and an existing matching
consolidated observation qualify. Text never acts as instructions or permissions.
"""
from __future__ import annotations
import re
from decimal import Decimal, InvalidOperation
from app.db.models import DocumentMetric


def comparative_revenue(chunks, anchors):
    anchors = [r for r in anchors if not r.is_derived and
               (r.metadata_json or {}).get('scope', 'consolidated').lower() == 'consolidated' and
               str((r.metadata_json or {}).get('segment') or '').strip().lower() in ('','company-level','group','consolidated')]
    if not anchors:
        return []
    candidates = []
    for chunk in chunks:
        if not chunk.page_number:
            continue
        # Leaf table context is bounded; page parents may contain unrelated segments.
        if (chunk.metadata_json or {}).get('chunk_level') == 'page_parent' or chunk.content_type == 'page_parent':
            continue
        section = chunk.section or chunk.chunk_text.split('\n', 1)[0]
        if re.search(r'\b(segment|standalone|adjusted|restated)\b', section, re.I):
            continue
        lines = chunk.chunk_text.splitlines()
        for index, line in enumerate(lines):
            if not line.strip().startswith('|'):
                continue
            header = [re.sub(r'<br\s*/?>', ' ', c).strip() for c in line.strip().strip('|').split('|')]
            if len(header) < 3:
                continue
            if re.search(r'\b(segment|standalone|adjusted|restated)\b', ' '.join(header), re.I):
                continue
            money = re.search(r'\b(USD|EUR|GBP|INR|JPY|CHF|CAD|AUD)\s+(bn|billion|mn|million|thousand|000)\b', header[0], re.I)
            if not money:
                continue
            years = [re.fullmatch(r'(?:FY\s*)?(20\d{2})', h, re.I) for h in header[1:]]
            if not all(years):
                continue
            years = [int(y.group(1)) for y in years]
            if len(set(years)) != len(years):
                continue
            unit, scale = money.group(1).upper(), money.group(2).lower()
            factor = Decimal(10) ** (9 if scale in ('bn','billion') else 6 if scale in ('mn','million') else 3)
            for row in lines[index+1:]:
                if not row.strip().startswith('|'):
                    break
                cells = [c.strip() for c in row.strip().strip('|').split('|')]
                if len(cells) != len(header) or not re.fullmatch(r'(?:total\s+)?revenue', cells[0], re.I):
                    continue
                try:
                    if not all(re.fullmatch(r'-?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?', c) for c in cells[1:]):
                        continue
                    values = {y: Decimal(c.replace(',', '')) * factor for y,c in zip(years,cells[1:])}
                except InvalidOperation:
                    continue
                shared = [a for a in anchors if a.fiscal_year in values and a.unit.upper() == unit]
                if not shared:
                    continue
                # A conflicting candidate cannot fill a missing column.
                if any(Decimal(str(a.raw_value)) != values[a.fiscal_year] for a in shared):
                    raise ValueError('Comparative revenue table conflicts with an existing reported observation; reconciliation required')
                for year, value in values.items():
                    candidates.append(DocumentMetric(document_uid=chunk.document_uid,
                        company_name=chunk.company_name, metric_name='Total Revenue',
                        fiscal_year=year, raw_value=float(value), unit=unit, source_page=chunk.page_number,
                        is_derived=False, metadata_json={'period':f'FY{year}', 'scope':'consolidated',
                            'chunk_id':chunk.chunk_uid, 'table':'Explicit comparative revenue table',
                            'source_display':f'{unit} {cells[1+years.index(year)]}{scale}',
                            'source_scale':scale, 'segment':(shared[0].metadata_json or {}).get('segment'),
                            'definition':(shared[0].metadata_json or {}).get('definition'),
                            'basis':(shared[0].metadata_json or {}).get('basis') or 'reported',
                            'recovery':'read_only_comparative_table'}))
    return candidates
