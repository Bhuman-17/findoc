import assert from 'node:assert/strict';
import {cardList, followupList, formatPct, fundBars, growthSeries, shortInr, safeLink} from './answerCards.mjs';

assert.deepEqual(cardList(null), []);
assert.equal(cardList({cards: [{type: 'quote'}, {type: 'evil'}, null, {type: 'news'}]}).length, 2);
assert.equal(cardList({cards: Array(9).fill({type: 'calc'})}).length, 4);
assert.deepEqual(followupList({followups: ['Latest news on Infosys', 'x', 7, 'a'.repeat(200)]}), ['Latest news on Infosys']);
assert.equal(formatPct(13.41), '+13.41%');
assert.equal(formatPct(-2), '-2.00%');
assert.equal(formatPct('n'), 'n/a');
assert.deepEqual(fundBars({returns: [{period: '5y', value_pct: 11.38}, {period: '1y', value_pct: 0.48}, {period: '3y', value_pct: 'x'}]}).map(r => r.period), ['1y', '5y']);
assert.equal(growthSeries({series: [{year: 1, invested: 120000, value: 128093}, {year: 'a'}]}).length, 1);
assert.equal(shortInr(5045760), '₹50.46L');
assert.equal(shortInr(12000000), '₹1.20Cr');
assert.equal(safeLink('javascript:alert(1)'), null);
assert.equal(safeLink('https://www.livemint.com/x'), 'https://www.livemint.com/x');
console.log('Answer cards: 13 assertions passed');
import {historySymbol, sliceRange, chartRows, rangeChange, friendlyDate, shortDate, gapTile} from './answerCards.mjs';
import { emiBars } from './answerCards.mjs';
import { rangeTiles } from './answerCards.mjs';
assert.equal(historySymbol('HDFCBANK.BSE'), 'HDFCBANK');
assert.equal(historySymbol('M&M.NS'), 'M&M');
assert.equal(historySymbol('../etc'), null);
const series = [{date: '2026-10-01', close: 100}, {date: '2026-11-05', close: 110}, {date: '2026-11-11', close: 121}];
assert.equal(sliceRange(series, 7).length, 2);
assert.equal(sliceRange(series, 366).length, 3);
const rows = chartRows([series, [{date: '2026-11-11', close: 50}]], 'pct');
assert.equal(rows.length, 3);
assert.equal(rows[2].s0, 21);
assert.equal(rows[2].p0, 121);
assert.equal(rows[2].s1, 0);
assert.equal(rangeChange(series), 21);
assert.equal(friendlyDate('2026-11-11 15:58'), '11 Nov 2026, 3:58 pm');
assert.equal(friendlyDate('2026-11-09'), '9 Nov 2026');
assert.equal(shortDate('2026-11-09'), '9 Nov');
assert.deepEqual(gapTile({ratio: 1.9414, difference: 761.3, pct: 94.14, unit: 'INR', higher: 'ICICI Bank', lower: 'HDFC Bank'}),
  {value: '1.94×', detail: '₹761.30 higher · +94.14%', caption: 'ICICI Bank vs HDFC Bank'});
assert.equal(gapTile(null), null);
console.log('Answer cards (release 11): 16 assertions passed');

{
  const yearly = Array.from({ length: 20 }, (_, i) => ({ year: i + 1, interest: 400000 - i * 19000, principal: 100000 + i * 20000 }));
  assert.deepEqual(emiBars({ yearly }).map(b => b.year), ['Y1', 'Y5', 'Y10', 'Y15', 'Y20']);
  assert.deepEqual(emiBars({ yearly: [] }), []);
  console.log('EMI bars (design v2): 2 assertions passed');
}

{
  assert.deepEqual(rangeTiles({ day: { low: 293.6, high: 301.85 }, week52: { low: 259.1, high: 411.4 } }),
    [{ label: 'Day range', value: '₹293.60 – ₹301.85' }, { label: '52-week range', value: '₹259.10 – ₹411.40' }]);
  assert.deepEqual(rangeTiles({ day: { low: 310, high: 300 } }), []);
  assert.deepEqual(rangeTiles(undefined), []);
  console.log('Quote range tiles (design v2 p3): 3 assertions passed');
}

import { unitValue, seriesTable, seriesCsv, seriesFileName, cardList as cards2 } from './answerCards.mjs';
{
  assert.equal(unitValue(81911.01, 'points'), '81,911.01');                 // indices: points, never ₹
  assert.equal(unitValue(1234.5, 'INR'), '₹1,234.50');
  assert.equal(unitValue(4050.2, 'USD per troy ounce'), '$4,050.20');
  const t = seriesTable([{ date: '2026-11-10', close: 100 }, { date: '2026-11-11', close: 102 }, { date: '2026-11-12', close: 'x' }]);
  assert.deepEqual(t, [{ date: '2026-11-10', close: 100, change: null }, { date: '2026-11-11', close: 102, change: 2 }]);
  const card = { type: 'series', period: { id: '6M' }, items: [{ label: 'Sensex', symbol: '^BSESN', unit: 'points',
    points: [{ date: '2026-11-11', close: 100 }, { date: '2026-11-12', close: 99 }] }] };
  assert.equal(seriesCsv(card), 'instrument,symbol,unit,date,close,change_pct\nSensex,^BSESN,points,2026-11-11,100.00,\nSensex,^BSESN,points,2026-11-12,99.00,-1.00\n');
  assert.equal(seriesFileName(card), 'sensex-6M.csv');
  assert.equal(cards2({ cards: [card] }).length, 1);
  console.log('Price-history card (step 1): 7 assertions passed');
}

// P1.3: the quote tile price becomes the chart's last point (tile/text/chart agree).
import {withLivePoint} from './answerCards.mjs';
{
  const pts = [{date: '2026-11-11', close: 1140}, {date: '2026-11-12', close: 1151.2}];
  assert.equal(withLivePoint(pts, {price: 1149.6, as_of: '2026-11-12T15:29+05:30'}).at(-1).close, 1149.6);
  assert.equal(withLivePoint(pts, {price: 1149.6, as_of: '2026-11-12T15:29+05:30'}).length, 2);
  assert.deepEqual(withLivePoint(pts, {price: 1160, as_of: '2026-11-13 10:05'}).at(-1), {date: '2026-11-13', close: 1160});
  assert.equal(withLivePoint(pts, {price: 1160, as_of: '2026-11-01'}), pts);
  assert.equal(withLivePoint(pts, {price: 'x', as_of: '2026-11-13'}), pts);
  assert.equal(withLivePoint(pts, null), pts);
}

// M05: index and commodity symbols chart through the history endpoint; paths stay rejected.
assert.equal(historySymbol('^NSEI'), '^NSEI');
assert.equal(historySymbol('GC=F'), 'GC=F');
assert.equal(historySymbol('INR=X'), 'INR=X');
assert.equal(historySymbol('^../x'), null);

// 2.2: exact table-row answers are rendered as cards
assert.deepEqual(cardList({cards: [{type: 'exact', page: 6, rows: [{rank: 1, label: 'A', value: 2}]}, {type: 'unknown'}]}).map(c => c.type), ['exact']);
