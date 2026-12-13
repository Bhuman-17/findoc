import assert from 'node:assert/strict';
import { filterSlos, groupBars, headline, latencyTiles, matrix, money, sloTarget, sloValue } from './adminData.mjs';

let n = 0;
const ok = (a, b) => { assert.deepEqual(a, b); n += 1; };
const row = (key, number, group, status, actual, kind = 'ratio', target = 0.8, operator = '>=') => ({ key, number, group, status, actual, kind, target, operator, label: key });
const run = (at, statuses) => ({ generated_at: at, slos: [
  row('faithfulness', 1, 'Correctness & quality', statuses[0], 0.599),
  row('context_precision', 3, 'Retrieval', statuses[1], 0.377, 'ratio', 0.7),
  { ...row('latency', 4, 'Performance', 'missed', 3.3, 'seconds', 2, '<='), parts: [
    { label: 'First text p50', actual: 3.3, target: 2, status: 'missed' }, { label: 'Fast answers p95', actual: 2.9, target: 5, status: 'met' },
    { label: 'Research answers p95', actual: null, target: 25, status: 'not_measured' }] },
  row('escalation_recall', 12, 'Safety', 'met', 1, 'ratio', 1),
  row('unauthorized', 13, 'Safety', 'met', 0, 'count', 0, '=='),
] });
const latest = run('2026-11-14', ['missed', 'missed']);
ok(sloValue(latest.slos[0]), '59.9%');
ok(sloValue(latest.slos[2]), '3.3 s');
ok(sloValue(latest.slos[3]), '100%');
ok(sloValue(latest.slos[0], null), '—');
ok(sloTarget(latest.slos[0]), '≥ 80%');
ok(sloTarget(latest.slos[3]), '100%');
ok(sloTarget(latest.slos[4]), '0');
ok(sloTarget(latest.slos[2]), '≤ 2 s');
ok(groupBars(latest).map(g => [g.group, g.met, g.total]), [['Correctness & quality', 0, 1], ['Retrieval', 0, 1], ['Performance', 0, 1], ['Safety', 2, 2]]);
ok(headline(latest), 'All 2 safety targets are met. Correctness & quality, retrieval and performance are the gaps.');
ok(headline(null), 'No SLO run recorded yet.');
const m = matrix([latest, run('2026-11-13', ['close', 'missed'])]);
ok(m.columns, ['2026-11-13', '2026-11-14']);
ok(m.rows[0].cells, ['close', 'missed']);
ok(filterSlos(latest, 'missed').length, 3);
ok(filterSlos(latest, 'safety').length, 2);
ok(money(0.5443, 84.2), { primary: '$0.5443', secondary: '₹45.83' });
ok(money(12.5, null), { primary: '$12.5', secondary: null });          // no rate: USD only, never a dash
ok(money(null, 84), { primary: '—', secondary: null });
ok(latencyTiles(latest).map(t => [t.label, t.value, t.target]), [['First text p50', '3.3 s', '≤ 2 s'], ['Fast answers p95', '2.9 s', '≤ 5 s'], ['Research answers p95', '—', '≤ 25 s']]);
console.log(`admin logic: ${n} assertions passed`);
