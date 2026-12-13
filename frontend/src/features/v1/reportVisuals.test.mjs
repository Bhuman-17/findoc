import assert from 'node:assert/strict';
import { enough, headline, otherFigures, periodSortKey, ratios, segmentGrowth, trendAcrossReports } from './reportVisuals.mjs';

const P1 = 'quarter ended 30 June 2026', P0 = 'Quarter ended 30th September 2025 (Q2 FY2026)';
const co = { scope: 'consolidated', segment: 'company-level' };
const q1 = [
  { metric: 'Total Revenue', value: 40000000000, unit: 'INR', page: 1, period: P1, ...co },
  { metric: 'Revenue Growth', value: 10, unit: '%', page: 1, period: P1, ...co },
  { metric: 'EBITDA', value: 6000000000, unit: 'INR', page: 1, period: P1, ...co },
  { metric: 'Net Income', value: 3000000000, unit: 'INR', page: 1, period: P1, ...co },
  { metric: 'Net Margin', value: 7.5, unit: '%', page: null, period: P1, ...co, derived: true },
  { metric: 'Revenue Growth', value: 50, unit: '%', page: 2, period: P1, scope: 'segment', segment: 'Snacks' },
  { metric: 'Revenue Growth', value: 8, unit: '%', page: 1, period: P1, scope: 'segment', segment: 'Salt' },
  { metric: 'Number of Stores', value: 400, unit: 'count', page: 3, period: P1, scope: 'segment', segment: 'Cafes' },
  { metric: 'Volume Growth', value: 2, unit: '%', page: 1, period: P1, scope: 'segment', segment: 'Tea' },
];

// Headline: stated growth only for revenue; prior year derived only there.
const h = headline(q1);
assert.deepEqual(h.map(r => r.name), ['Revenue', 'EBITDA', 'Net profit']);
assert.equal(h[0].value, 4000); assert.equal(h[0].growth, 10); assert.equal(h[0].prior, 3636.4); assert.equal(h[0].page, 1);
assert.equal(h[1].growth, null); assert.equal(h[1].prior, null, 'no derived value without a stated growth %');

// Ratios are calculated and say from which page.
const r = ratios(q1);
assert.deepEqual(r.map(x => [x.name, x.value, x.note]), [['EBITDA margin', 15, 'calculated from p.1'], ['Net margin', 7.5, 'calculated from p.1']]);

// Segments: highest first, each with its page. Non-rupee figures: counts and volume growth, never the derived margin row.
assert.deepEqual(segmentGrowth(q1).map(s => [s.name, s.value, s.page]), [['Snacks', 50, 2], ['Salt', 8, 1]]);
const o = otherFigures(q1).map(x => x.name);
assert.ok(o.includes('Number of Stores · Cafes') && o.includes('Volume Growth · Tea') && !o.some(n => /Net Margin/.test(n)));

// Trend across two reports of the same company (legal-name variants), oldest first, linked to report + page.
const q0 = [{ metric: 'Total Revenue', value: 36000000000, unit: 'INR', page: 1, period: P0, ...co },
            { metric: 'EBITDA', value: 5000000000, unit: 'INR', page: 1, period: P0, ...co }];
const t = trendAcrossReports([
  { company: 'Northwind Foods Limited', label: 'Q1 FY27', documentId: 'b', metrics: q1 },
  { company: 'NORTHWIND FOODS LTD', label: 'Q2 FY26', documentId: 'a', metrics: q0 },
  { company: 'Other Co', label: 'X', documentId: 'c', metrics: q0 },
]);
assert.deepEqual(t.points.map(p => p.report), ['Q2 FY26', 'Q1 FY27']);
assert.deepEqual(t.metrics, ['Revenue', 'EBITDA']);
assert.equal(t.points[1]['Revenue page'], 1);
assert.equal(trendAcrossReports([{ company: 'Solo', label: 'A', metrics: q1 }]), null);

// Empty / thin data: no chart.
assert.deepEqual(headline([]), []); assert.deepEqual(ratios([{ metric: 'EBITDA', value: 1, unit: 'INR', ...co }]), []);
assert.equal(enough([1]), false); assert.equal(enough([1, 2]), true);
assert.equal(periodSortKey(P0) < periodSortKey(P1), true);
console.log('reportVisuals: all assertions passed');
// Rupee segment cards and other company-level rupee figures (net debt) for conglomerate releases.
{
  const { segmentCards, otherMoney } = await import('./reportVisuals.mjs');
  const seg = (segment, metric, value, unit, page) => ({ metric, value, unit, page, period: P1, scope: 'segment', segment });
  const rows = [...q1, seg('Digital', 'Total Revenue', 371190000000, 'INR', 4), seg('Digital', 'EBITDA', 159310000000, 'INR', 4),
    seg('Digital', 'Revenue Growth', 17.7, '%', 4), seg('Retail', 'Total Revenue', 763020000000, 'INR', 8),
    { metric: 'Net Debt', value: 1164380000000, unit: 'INR', page: 1, period: P1, ...co }];
  const cards = segmentCards(rows);
  assert.deepEqual(cards.map(c => c.segment), ['Digital', 'Retail'], 'only segments with rupee figures; growth-only segments stay in the growth chart');
  assert.equal(cards[0].items.find(i => i.name === 'EBITDA').display, '₹15,931 cr');
  assert.equal(cards[0].items.find(i => i.name === 'EBITDA').page, 4);
  assert.deepEqual(otherMoney(rows).map(o => [o.name, o.display, o.page]), [['Net Debt', '₹1,16,438 cr', 1]]);
}
console.log('reportVisuals: segment cards passed');
