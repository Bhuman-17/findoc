import assert from 'node:assert/strict';
import { docStatus, docType, filterDocs, fivePoints, groupDocs, keyNumbers, missingMetrics, periodBadge, changeText } from './reportsData.mjs';

let n = 0;
const ok = (a, b) => { assert.deepEqual(a, b); n += 1; };
const docs = [
  { document_id: 'a', kind: 'report', display_name: 'Tata Consumer Products Limited Q1 FY27 Results', status: 'processed' },
  { document_id: 'b', kind: 'report', display_name: 'Infosys Annual Report FY26', status: 'processed' },
  { document_id: 'p', kind: 'policy', display_name: 'Investment Strategy & Portfolio Allocation Guide', status: 'processed' },
  { document_id: 'x', kind: 'report', display_name: 'Scanned bank statement', status: 'failed' },
];
ok(docs.map(docType), ['results', 'annual', 'policy', 'other']);
ok(filterDocs(docs, '', 'policies').map(d => d.document_id), ['p']);
ok(filterDocs(docs, 'infosys').map(d => d.document_id), ['b']);
ok(groupDocs(docs).map(g => [g.label, g.items.length]), [['Company reports', 3], ['Policies', 1]]);
ok(docStatus(docs[0]), { state: 'ready' });
ok(docStatus(docs[3]), { state: 'failed' });
ok(docStatus(docs[0], { document_uid: 'a', status: 'running', progress: 61.6 }), { state: 'reading', pct: 62 });

ok(periodBadge('Quarter ended 30th June 2026'), 'APR–JUN 2026');
ok(periodBadge('Quarter ended 31st December 2025'), 'OCT–DEC 2025');
ok(periodBadge('', 2026), 'FY26');
ok(periodBadge('', null), '');

const metrics = [
  { metric: 'Revenue from operations', value: 50000000000, unit: 'INR', year: 2026, period: 'Q1 FY27', page: 4 },
  { metric: 'Revenue from operations', value: 45000000000, unit: 'INR', year: 2025, period: 'Q1 FY26', page: 4 },
  { metric: 'EBITDA', value: 7300000000, unit: 'INR', year: 2026, page: 1 },
  { metric: 'EBITDA margin', value: 14.6, unit: '%', year: 2026, page: 5 },
  { metric: 'EBITDA margin', value: 15.0, unit: '%', year: 2025, page: 5 },
  { metric: 'Segment X', value: 1, unit: 'INR', year: 2026, page: 9 },
];
const k = keyNumbers(metrics);
ok(k.map(x => [x.name, x.value, x.page]), [['Revenue', '₹5,000 cr', 4], ['EBITDA', '₹730 cr', 1], ['EBITDA margin', '14.6%', 5]]);
ok(changeText(k[0].change), '▲ 11.1%');
ok(changeText(k[2].change), '▼ 0.4 pts');
ok(missingMetrics(metrics), ['Net profit', 'EPS', 'Operating cash flow', 'Total debt', 'Return on equity']);
const pts = fivePoints(metrics, [{ signal: 'Tea costs pressured margins', page: 6 }]);
ok(pts.length, 4);
ok(pts[0], { text: 'Revenue ₹5,000 cr, up 11.1% from ₹4,500 cr (Q1 FY27).', page: 4 });
ok(pts[3], { text: 'Tea costs pressured margins.', page: 6 });
ok(fivePoints([], []), []);                         // nothing found: no invented points
console.log(`reports logic: ${n} assertions passed`);
import { cleanText } from './reportsData.mjs';
assert.equal(cleanText('Rose from â‚¹14,942 crore â€” up'), 'Rose from ₹14,942 crore — up');
assert.equal(cleanText('plain ₹ text'), 'plain ₹ text');
console.log('reports text repair: 2 assertions passed');
assert.deepEqual(keyNumbers([null, { metric: 'EBITDA', value: 5e7, unit: 'INR', year: 2026, page: 2 }]).map(x => x.name), ['EBITDA']);
console.log('reports null metric: 1 assertion passed');
