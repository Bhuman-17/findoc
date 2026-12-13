"""Append current status sheets while preserving original Excel sheet XML.

The input workbook is never rewritten. Conditional formatting, formulae and
other original package entries are retained, rather than round-tripped through
an Excel library. Status JSON contains `plan` and `provenance` arrays of rows.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import tempfile
import xml.etree.ElementTree as ET
import zipfile

MAIN = 'http://schemas.openxmlformats.org/spreadsheetml/2006/main'
REL = 'http://schemas.openxmlformats.org/officeDocument/2006/relationships'
PKG = 'http://schemas.openxmlformats.org/package/2006/relationships'
TYPES = 'http://schemas.openxmlformats.org/package/2006/content-types'


def _sheet(rows):
    root = ET.Element(f'{{{MAIN}}}worksheet')
    data = ET.SubElement(root, f'{{{MAIN}}}sheetData')
    for i, values in enumerate(rows, 1):
        row = ET.SubElement(data, f'{{{MAIN}}}row', r=str(i))
        for value in values:
            cell = ET.SubElement(row, f'{{{MAIN}}}c', t='inlineStr')
            text = ET.SubElement(ET.SubElement(cell, f'{{{MAIN}}}is'), f'{{{MAIN}}}t')
            text.text = str(value)
    return ET.tostring(root, encoding='utf-8', xml_declaration=True)


def consolidate(original: Path, destination: Path, status: dict):
    if original.resolve() == destination.resolve():
        raise ValueError('The original tracker must remain untouched')
    before = hashlib.sha256(original.read_bytes()).hexdigest()
    with zipfile.ZipFile(original) as z:
        entries = {n: z.read(n) for n in z.namelist()}
    workbook = ET.fromstring(entries['xl/workbook.xml'])
    relationships = ET.fromstring(entries['xl/_rels/workbook.xml.rels'])
    content_types = ET.fromstring(entries['[Content_Types].xml'])
    sheets = workbook.find(f'{{{MAIN}}}sheets')
    names = {s.attrib['name'] for s in sheets}
    used_relationships = {r.attrib['Id'] for r in relationships}
    sheet_id = max(int(s.attrib['sheetId']) for s in sheets)
    additions = {}
    for name, key in [('Master Plan', 'plan'), ('Provenance', 'provenance')]:
        if name in names:
            raise ValueError('Original already contains a current-status sheet')
        sheet_id += 1
        index = sheet_id
        while f'xl/worksheets/sheet{index}.xml' in entries or f'rId{index}' in used_relationships:
            index += 1
        used_relationships.add(f'rId{index}')
        path = f'xl/worksheets/sheet{index}.xml'
        ET.SubElement(sheets, f'{{{MAIN}}}sheet', name=name, sheetId=str(sheet_id),
                      attrib={f'{{{REL}}}id': f'rId{index}'})
        ET.SubElement(relationships, f'{{{PKG}}}Relationship', Id=f'rId{index}',
                      Type=REL+'/worksheet', Target=f'/xl/worksheets/sheet{index}.xml')
        ET.SubElement(content_types, f'{{{TYPES}}}Override', PartName='/'+path,
                      ContentType='application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml')
        additions[path] = _sheet(status[key])
    changed = {'xl/workbook.xml': workbook, 'xl/_rels/workbook.xml.rels': relationships,
               '[Content_Types].xml': content_types}
    updated = {n: ET.tostring(v, encoding='utf-8', xml_declaration=True) for n, v in changed.items()}
    destination.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary = tempfile.mkstemp(suffix='.xlsx', dir=destination.parent)
    os.close(descriptor)
    try:
        with zipfile.ZipFile(temporary, 'w', zipfile.ZIP_DEFLATED) as z:
            for n, body in {**entries, **updated, **additions}.items():
                z.writestr(n, body)
        with zipfile.ZipFile(temporary) as z:
            assert z.testzip() is None
            assert all(z.read(n) == body for n, body in entries.items() if n not in changed)
        assert hashlib.sha256(original.read_bytes()).hexdigest() == before
        os.replace(temporary, destination)
    finally:
        if Path(temporary).exists():
            Path(temporary).unlink()
    return {'original_sha256': before, 'original_unchanged': True,
            'original_entries_preserved': len(entries)-len(changed), 'new_sheets': ['Master Plan', 'Provenance']}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('original', type=Path)
    parser.add_argument('destination', type=Path)
    parser.add_argument('status_json', type=Path)
    args = parser.parse_args()
    print(json.dumps(consolidate(args.original, args.destination,
                                json.loads(args.status_json.read_text(encoding='utf-8')))))
