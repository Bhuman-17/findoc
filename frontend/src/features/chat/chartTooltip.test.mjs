// v1.4.1 regression: the chart tooltip formatter must never throw. Recharts calls formatter(value, NAME, entry) where
// NAME is the series name ("Tata Motors PV"), not the dataKey ("s0"); the old code read items[NaN].unit and the
// uncaught TypeError blanked the whole app when the mouse passed over a daily-closes chart.
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';
import { seriesIndex, seriesTooltip } from './answerCards.mjs';

const items = [{ symbol: 'TMPV', label: 'Tata Motors PV', unit: 'INR' }];

test('real Recharts call (name as key, dataKey on the entry) finds the series and formats the price', () => {
  const entry = { dataKey: 's0', name: 'Tata Motors PV', payload: { date: '2026-11-27', s0: 269.3 } };
  assert.equal(seriesIndex('Tata Motors PV', entry, items), 0);
  assert.deepEqual(seriesTooltip(269.3, 'Tata Motors PV', entry, { items }), ['₹269.30', 'Tata Motors PV']);
});

test('missing series meta never throws: plain number, best-effort label', () => {
  for (const [key, entry, list] of [
    ['Tata Motors PV', undefined, []],                  // no items at all
    ['Unknown series', { payload: {} }, items],          // name not found, no dataKey
    ['s7', { dataKey: 's7' }, items],                    // dataKey out of range
    [undefined, undefined, undefined],                   // nothing at all
    ['Tata Motors PV', { dataKey: 's0' }, [{ label: 'Tata Motors PV' }]],   // series without a unit
  ]) {
    assert.doesNotThrow(() => seriesTooltip(1234.5, key, entry, { items: list }));
    const [text] = seriesTooltip(1234.5, key, entry, { items: list });
    assert.equal(typeof text, 'string');
  }
  assert.deepEqual(seriesTooltip(1234.5, 'Unknown series', { payload: {} }, { items }), ['1,234.5', 'Unknown series']);
});

test('compare mode: % change plus the price of the same series, never throws without a price', () => {
  const two = [...items, { symbol: 'M&M', label: 'Mahindra & Mahindra', unit: 'INR' }];
  const entry = { dataKey: 's1', payload: { s1: 2.5, p1: 3120 } };
  const [text, label] = seriesTooltip(2.5, 'Mahindra & Mahindra', entry, { items: two, compare: true });
  assert.match(text, /3,120\.00/); assert.equal(label, 'Mahindra & Mahindra');
  assert.doesNotThrow(() => seriesTooltip(2.5, 'Nope', { payload: {} }, { items: two, compare: true }));
});

test('charts are wrapped in an error boundary and the app has a top-level boundary', () => {
  const cards = readFileSync(new URL('./AnswerCards.jsx', import.meta.url), 'utf8');
  assert.equal((cards.match(/<ChartBoundary height=/g) || []).length, 2);
  assert.doesNotMatch(cards, /Number\(String\(key\)\.slice\(1\)\)/, 'no index from the series name any more');
  const main = readFileSync(new URL('../../main.jsx', import.meta.url), 'utf8');
  assert.match(main, /render\(<AppErrorBoundary>/);
  const mascot = readFileSync(new URL('../../mascot/FinMascot3D.jsx', import.meta.url), 'utf8');
  assert.match(mascot, /webglcontextrestored/);
});
