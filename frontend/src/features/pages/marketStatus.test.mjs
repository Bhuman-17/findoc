import { test } from 'node:test';
import assert from 'node:assert/strict';
import { marketHeader, refreshFeedback } from './marketStatus.mjs';

test('closed header uses observed close date in IST, not checked time', () => {
  assert.equal(marketHeader({ market_status: { open: false, last_close: '2026-11-13T10:00:00Z', checked_at: '2026-11-15T12:00:00Z' } }),
    'Last close Fri 13 Nov 2026, 15:30 IST · market closed');
});
test('missing close is explicit', () => {
  assert.equal(marketHeader({ market_status: { open: false } }), 'Last close unavailable · market closed');
});
test('refresh spins and disables while pending, then says checked just now', () => {
  const pending = refreshFeedback({ loading: true });
  assert.equal(pending.spinning, true);
  assert.equal(pending.disabled, true);
  assert.equal(pending.text, 'Checking…');
  const done = refreshFeedback({ loading: false, checkedAt: 1000, now: 1000 });
  assert.equal(done.spinning, false);
  assert.equal(done.disabled, false);
  assert.equal(done.text, 'Checked just now');
});
test('checked text ages', () => {
  assert.equal(refreshFeedback({ checkedAt: 1000, now: 61000 }).text, 'Checked 1 min ago');
  assert.equal(refreshFeedback({ checkedAt: 1000, now: 181000 }).text, 'Checked 3 min ago');
});
test('closed response explains no new prices', () => {
  assert.equal(refreshFeedback({ checkedAt: 1000, status: { open: false } }).closedNote, 'no new prices — market closed');
});
test('cached response explains refresh interval', () => {
  assert.equal(refreshFeedback({ checkedAt: 1000, status: { cached: true } }).cachedNote, 'Prices refresh every 60 s');
  assert.equal(refreshFeedback({ checkedAt: 1000, status: { cached: false } }).cachedNote, '');
});
test('initial and pending states do not claim completion', () => {
  assert.equal(refreshFeedback({}).text, '');
  assert.equal(refreshFeedback({ loading: true, checkedAt: 1000, status: { open: false, cached: true } }).closedNote, '');
});

test('failed refresh clears previous success feedback and notes', () => {
  const failed = refreshFeedback({ loading: false, checkedAt: 1000, now: 61000,
    status: { open: false, cached: true }, error: 'Request failed' });
  assert.deepEqual(failed, { spinning: false, disabled: false, text: '', closedNote: '', cachedNote: '' });
});
