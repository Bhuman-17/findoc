import assert from 'node:assert/strict';
import { agentState, elapsedLabel, inr, isV2, lakh, ratingClass, understoodChips } from './boardV2Data.mjs';

assert.equal(inr(1000000), '₹10,00,000');
assert.equal(inr('x'), '—');
assert.equal(lakh(1000000), '₹10 lakh');
assert.equal(lakh(1500000), '₹15 lakh');
assert.equal(lakh(823827), '₹8.24 lakh');
assert.equal(lakh(25000000), '₹2.5 crore');
assert.equal(lakh(50000), '₹50,000');
assert.equal(elapsedLabel(72), '1:12');
assert.equal(ratingClass('Strong'), 's');
assert.equal(ratingClass('High'), 'w');
assert.equal(ratingClass('Unknown'), 'u');
const plan = { not_needed: ['mutual_fund'] };
assert.equal(agentState('mutual_fund', {}, plan, 'running').label, 'Not needed');
assert.equal(agentState('market', { market: { status: 'done', elapsed_ms: 4100 } }, plan, 'running').label, 'Done · 4 s');
assert.equal(agentState('risk', { risk: { status: 'started' } }, plan, 'running').label, 'Working…');
assert.equal(agentState('risk', {}, plan, 'running').label, 'Waiting');
assert.equal(agentState('risk', {}, plan, 'paused').label, 'Stopped');
assert.deepEqual(understoodChips({ amount: 1000000, months: 60, risk: 'balanced', companies: ['TCS', 'Infosys'], sources: 'live prices + web' }),
  ['Amount ₹10,00,000', '5 years', 'Balanced risk', 'TCS · Infosys', 'Sources: live prices + web']);
assert.ok(isV2({ request: { _engine: 'v2' } }) && !isV2({ request: {} }));
console.log('Investment Board v2 data: 19 assertions passed');
