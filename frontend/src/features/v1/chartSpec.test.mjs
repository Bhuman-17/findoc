import assert from 'node:assert/strict';
import { allowedTypes, dataTable, sourceChips, validChart, waterfallRows } from './chartSpec.mjs';

let n = 0;
const ok = (a, b) => { assert.deepEqual(a, b); n += 1; };
const spec = {
  type: 'chart', chart_type: 'combo', title: 'Quarterly revenue and growth', takeaway: 't',
  x: { key: 'q', label: 'Quarter' },
  series: [{ key: 'rev', name: 'Revenue', unit: '₹ cr', kind: 'bar' }, { key: 'g', name: 'Growth vs last year', unit: '%', kind: 'line', axis: 'right' }],
  rows: [{ q: 'Q1 FY26', rev: 100, g: 5, _src: { rev: { page: 4, table: true }, g: { page: 4 } } },
         { q: 'Q2 FY26', rev: 120, g: null, _src: { rev: { page: 7, image: true } } }],
  sources: [{ page: 7, image: true }, { page: 4, table: true }, { page: 4, table: true }],
};
ok(validChart(spec), true);
ok(validChart({ ...spec, rows: [{ q: 'x', rev: null, g: null }] }), false);   // no real value: nothing to draw
ok(validChart({ type: 'quote' }), false);
ok(allowedTypes(spec), ['combo', 'bar', 'line', 'waterfall', 'scatter'].filter(t => t !== 'scatter'));
const one = { ...spec, chart_type: 'pie', series: [spec.series[0]] };
ok(allowedTypes(one), ['pie', 'bar', 'line', 'waterfall']);
ok(waterfallRows(one).map(r => [r.base, r.delta, r.up]), [[0, 100, true], [100, 20, true]]);
ok(dataTable(spec), { columns: ['Quarter', 'Revenue (₹ cr)', 'Growth vs last year (%)', 'Source'],
  rows: [['Q1 FY26', 100, 5, 'p. 4'], ['Q2 FY26', 120, null, 'p. 7 (image)']] });
ok(sourceChips(spec), [{ page: 4, image: false, table: true, label: undefined }, { page: 7, image: true, table: false, label: undefined }]);
console.log(`chart spec: ${n} assertions passed`);
