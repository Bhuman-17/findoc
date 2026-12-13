import assert from 'node:assert/strict';
import { otherCharts, priceCharts, sliceDays, statementCharts, tailRiskChart, volatilityChart } from './boardChartData.mjs';

const ev = (source, as_of, entity) => [{ source, as_of, entity }];
const charts = [
  { title: 'Suzlon Energy Limited - Revenue from Operations', kind: 'line', unit: 'INR crore', data: [{ label: 'FY2025', value: 10851.32 }, { label: 'FY2026', value: 16679.11 }], evidence: ev('Suzlon AR', '2026-05-30') },
  { title: 'Tata Power Company Limited - Revenue from Operations', kind: 'line', unit: 'INR crore', data: [{ label: 'FY2025', value: 65478.24 }, { label: 'FY2026', value: 62428.59 }], evidence: ev('Tata Power AR', '2026-05-12') },
  { title: 'SUZLON - historical weekly tail returns', kind: 'bar', unit: '%', data: [{ label: 'VaR: 5th percentile', value: -9.36 }, { label: 'Expected shortfall', value: -11.5 }, { label: 'Worst observed week', value: -16.37 }], evidence: ev('Alpha Vantage', '2026-11-12', 'Suzlon Energy') },
  { title: 'ADANIGREEN - historical weekly tail returns', kind: 'bar', unit: '%', data: [{ label: 'VaR: 5th percentile', value: -9.4 }, { label: 'Expected shortfall', value: -18.95 }, { label: 'Worst observed week', value: -37.07 }], evidence: ev('Alpha Vantage', '2026-11-12', 'Adani Green Energy') },
  { title: 'Suzlon Energy - adjusted weekly price', kind: 'line', unit: 'INR', data: Array.from({ length: 260 }, (_, i) => ({ label: new Date(Date.UTC(2021, 10, 12) + i * 7 * 86400000).toISOString().slice(0, 10), value: 6 + i * 0.2 })), evidence: ev('Alpha Vantage', '2026-11-12') },
  { title: 'Historical annualised price volatility', kind: 'bar', unit: '%', data: [{ label: 'TATAPOWER', value: 28.3 }, { label: 'ADANIGREEN', value: 60.17 }, { label: 'SUZLON', value: 54.92 }], evidence: ev('Alpha Vantage', '2026-11-12') },
  { title: 'Something else', kind: 'bar', unit: 'x', data: [{ label: 'a', value: 1 }] },
];

const [rev] = statementCharts(charts);
assert.equal(rev.title, 'Revenue from Operations (₹ crore) · FY2025 vs FY2026');
assert.deepEqual(rev.periods, ['FY2025', 'FY2026']);
assert.equal(rev.rows[0].company, 'Suzlon Energy');
assert.equal(Math.round(rev.rows[0].change * 10) / 10, 53.7);             // % change printed on the bar
assert.match(rev.takeaway, /^Suzlon Energy changed most \(\+53\.7%\); Tata Power least \(-4\.7%\)\.$/);
assert.equal(rev.asOf, '2026-05-30');

const tail = tailRiskChart(charts);
assert.deepEqual(tail.rows.map(r => r.company), ['Adani Green Energy', 'Suzlon Energy']);   // highest risk first
assert.equal(tail.min, -37.07);                                                          // axis spans 0 .. worst
assert.match(tail.takeaway, /Adani Green Energy has the deepest losses: worst week -37\.1%/);

const [price] = priceCharts(charts);
assert.match(price.title, /Suzlon Energy · weekly closing price \(₹\)/);
assert.ok(sliceDays(price.points, 366).length < sliceDays(price.points, 1096).length);

const vol = volatilityChart(charts);
assert.deepEqual(vol.rows.map(r => r.company), ['ADANIGREEN', 'SUZLON', 'TATAPOWER']);
assert.match(vol.takeaway, /ADANIGREEN swings most \(60\.2% a year\), about 2\.1× TATAPOWER/);

assert.deepEqual(otherCharts(charts).map(c => c.title), ['Something else']);              // nothing lost
console.log('Investment Board charts (Step 3): 15 assertions passed');
