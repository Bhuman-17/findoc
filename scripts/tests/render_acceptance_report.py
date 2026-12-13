"""Render truthful acceptance reports from captured UI observations."""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
QA = ROOT / 'docs' / 'qa'


def render():
    cases = json.loads((QA / 'ACCEPTANCE_60.json').read_text(encoding='utf-8-sig'))
    observations = []
    capture = QA / 'evidence' / 'acceptance-baseline.json'
    if capture.exists():
        observations = json.loads(capture.read_text(encoding='utf-8-sig'))
    by_id = {row['id']: row for row in observations}
    for case in cases:
        row = by_id.get(case['id'])
        if not row:
            if case['id'] >= 46:
                case['limitations'] = ['Investment Board prerequisites are not implemented; prompt is not a passing graph test.']
            continue
        case['actual'] = row.get('rendered') or row.get('answer')
        case['source_mode'] = row.get('source_mode')
        request = row.get('request') or {}
        payload = row.get('payload') or {}
        case['selected_document'] = request.get('document_id') or request.get('workspace_context', {}).get('focus', {}).get('documentId') or row.get('selected_document')
        case['selected_kpi'] = request.get('workspace_context', {}).get('selection', {}).get('metric')
        case['trace_id'] = payload.get('trace_id') or row.get('trace_id')
        case['evidence'] = [row['screenshot']] if row.get('screenshot') else []
        # Status must be assigned by reviewing the actual result, never HTTP alone.
        case['status'] = row.get('status', 'PARTIAL')
        case['limitations'] = row.get('limitations', ['Captured response awaits full value/citation/UI acceptance review.'])
    (QA / 'ACCEPTANCE_60.json').write_text(json.dumps(cases, indent=2, ensure_ascii=False), encoding='utf-8')
    for filename, subset in [('ACCEPTANCE_25.md', cases[:25]), ('ACCEPTANCE_60.md', cases)]:
        lines = ['# Financial acceptance — 15 October 2026', '',
                 'Exact prompts imported from fixtures/ACCEPTANCE_60_SOURCE.md. Browser observations and offline regressions are separate. PARTIAL includes captured cases whose full evidence checks remain incomplete. NOT RUN is not a pass.', '']
        for case in subset:
            lines += [f"## Q{case['id']} — {case['status']}", '', f"**Prompt:** {case['prompt']}", '',
                      f"**Expected:** {case['expected']}", '', f"**Actual:** {case['actual'] or 'Not executed.'}", '',
                      f"**Context:** source mode {case['source_mode'] or 'not recorded'}, selected document {case['selected_document'] or 'not recorded'}, KPI {case['selected_kpi'] or 'none recorded'}.", '']
            if case.get('trace_id'):
                lines += [f"**Trace:** `{case['trace_id']}`.", '']
            if case['evidence']:
                lines += ['**Evidence:** ' + ', '.join(f'[{Path(p).name}]({p})' for p in case['evidence']), '']
            if case['limitations']:
                lines += ['**Limitations:** ' + ' '.join(case['limitations']), '']
        (QA / filename).write_text('\n'.join(lines), encoding='utf-8')


if __name__ == '__main__':
    render()
