import assert from 'node:assert/strict';
import { allocationSlices, kpis, formatCrore, checkLabel, policyName } from './portfolioReview.mjs';

const review = { portfolio: { name: 'Global Growth Fund', risk_category: 'High', total_value: 250000000, benchmark: 'MSCI World' },
  holdings: [{ asset: 'Apple Inc', allocation_pct: 8.5 }, { asset: 'Microsoft Corp', allocation_pct: 7.2 }], listed_pct: 15.7,
  checks: [{ asset: 'Apple Inc', allocation_pct: 8.5, issuer_limit_pct: 5, issuer_limit_breached: true }], breaches: 2, needs_human_review: true };
const slices = allocationSlices(review);
assert.deepEqual(slices.map(s => s.name), ['Apple Inc', 'Microsoft Corp', 'Not in the data']);
assert.equal(slices[2].value, 84.3);
const k = kpis(review);
assert.equal(k[0].value, '₹25 cr');
assert.equal(k[1].note, 'Single-company limit 5%');
assert.equal(k[2].tone, 'warn');
assert.equal(formatCrore(500000), '₹5 lakh');
assert.equal(checkLabel(review.checks[0]), 'Over by 3.5 pts');
assert.equal(checkLabel({ allocation_pct: 4, limit_pct: 5, breached: false }), 'Within limit');
assert.equal(policyName('capstone-policy-07', [2, 3]), 'Investment Risk Assessment Framework, pp. 2–3');
assert.equal(policyName('capstone-policy-01', 1), 'Investment Strategy & Allocation Guide, p. 1');
assert.equal(policyName('unknown'), 'Investment policy');
console.log('Portfolio review: 11 assertions passed');
