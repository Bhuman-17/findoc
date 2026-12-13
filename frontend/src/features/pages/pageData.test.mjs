import assert from 'node:assert/strict';
import { NAV, FEATURES, inr, pct, heat, mergeSeries, faceValue, faceWidths, parseTyped, terminal, currentLine, elapsed,
  scoreBand, companyReports, docName, streamed, holdingText } from './pageData.mjs';

let n = 0;
const ok = (a, b) => { assert.deepEqual(a, b); n += 1; };

ok(NAV.map(x => x[1]), ['Ask FinDoc', 'Markets today', 'Investment Board', 'Portfolio check-up', 'Compare companies', 'My reports']);
ok(FEATURES.legacyPortfolioTools, false);
ok(inr(300000), '₹3 lakh');
ok(inr(12500000), '₹1.25 crore');
ok(inr(45000), '₹45,000');
ok(inr(250000), '₹2.5 lakh');
ok(inr(null), '—');
ok(pct(1.234), '+1.23%');
ok(pct(-0.5), '−0.50%');
ok(heat(1.6), 'heat-up-3');
ok(heat(-0.3), 'heat-down-1');
ok(heat(null), 'heat-0');
ok(mergeSeries([{ year: '2024', value: 1 }], [{ year: '2024', value: 2 }, { year: '2025', value: 3 }], 'year'),
  [{ year: '2024', a: 1, b: 2 }, { year: '2025', b: 3 }]);
ok(faceValue({ unit: '₹ cr', a: 35540.9 }, 'a'), '₹35,541 cr');
ok(faceValue({ unit: 'x', b: 0.0912 }, 'b'), '0.09x');
ok(faceValue({ unit: '%', a: 15.78 }, 'a'), '15.8%');
ok(faceWidths({ a: 50, b: 25 }), { a: 100, b: 50 });
ok(faceWidths({ a: -10, b: 5 }), { a: 100, b: 50 });
ok(parseTyped('Reliance ₹3 lakh, Bajaj Finance 2 lakh; Titan 20\nAsian Paints 10%'),
  [{ name: 'Reliance', amount: 300000 }, { name: 'Bajaj Finance', amount: 200000 }, { name: 'Titan', quantity: 20 }, { name: 'Asian Paints', pct: 10 }]);
ok(parseTyped('Nippon India Small Cap Fund ₹1 lakh'), [{ name: 'Nippon India Small Cap Fund', amount: 100000 }]);
ok(parseTyped('L&T 15'), [{ name: 'L&T', quantity: 15 }]);
ok(parseTyped('just a name')[0].error, 'Add an amount (₹), a quantity or a %.');
ok(holdingText({ name: 'SBI', amount: 100000 }), 'SBI ₹1 lakh');
ok(terminal('completed') && terminal('stopped') && !terminal('running'), true);
ok(currentLine({ status: 'running', current: 'Fetching live prices…' }), 'Fetching live prices…');
ok(currentLine({ status: 'failed', errors: { _job: 'Boom' } }), 'Boom');
ok(elapsed(75), '1 min 15 s');
ok(scoreBand(70), 'amber');
ok(companyReports([{ kind: 'policy' }, { kind: 'report', company_name: 'Infosys' }, { company_name: 'FinDoc educational policy' }]).length, 1);
ok(docName({ display_name: 'Infosys Annual Report FY26', filename: 'AR_29313.pdf' }), 'Infosys Annual Report FY26');
ok(streamed('one two three', 2), 'one two ');
console.log(`Pages (Markets/Compare/Portfolio): ${n} assertions passed`);
import { rebalanceText } from './pageData.mjs';
{
  const h = [{ label: 'Reliance Industries', weight: 37.5 }, { label: 'Bajaj Finance', weight: 25 }, { label: 'Asian Paints', weight: 12.5 },
    { label: 'State Bank of India', weight: 12.5 }, { label: 'Nippon India Small Cap Fund (Direct, Growth)', weight: 12.5 }];
  assert.equal(rebalanceText({ risk: 'medium', total: 800000, holdings: h, extra: 200000 }),
    'Rebalance my medium-risk portfolio: ₹10 lakh in total (₹8 lakh held now plus ₹2 lakh new money) across Reliance Industries, Bajaj Finance, Asian Paints, State Bank of India and Nippon India Small Cap Fund (Direct, Growth).');
  const eight = [...h, { label: 'ITC', weight: 5 }, { label: 'TCS', weight: 3 }, { label: 'Wipro', weight: 2 }];
  assert.match(rebalanceText({ risk: 'high', total: 417000, holdings: eight }), /worth ₹4\.17 lakh across .* plus 3 smaller holdings \(10%\)\.$/);
  console.log('Rebalance hand-off text: 2 assertions passed');
}
import { changeTile } from './pageData.mjs';
{
  assert.deepEqual(changeTile({ label: 'Total Revenue', unit: 'INR', before: 49660000000, after: 53490000000 }),
    { value: '₹5,349 crore', was: '₹4,966 crore', change: '+7.71%'.replace('7.71', '7.7'), dir: 'up' });
  assert.deepEqual(changeTile({ label: 'Revenue Growth', unit: '%', before: 18, after: 12 }), { value: '12.0%', was: '18.0%', change: '−6.0 pts', dir: 'down' });
  assert.equal(changeTile({ label: 'Operating margin', unit: '%', before: 15, after: 15.2, change_unit: 'points' }).change, '+0.2 pts');
  assert.equal(changeTile({ label: 'Revenue', unit: '₹ cr', before: 33000, after: 35541 }).value, '₹35,541 cr');
  console.log('What changed tiles: 4 assertions passed');
}

{ const { currentLine } = await import('./pageData.mjs');
  assert.equal(currentLine({ status: 'queued', queue: { text: "You're 2nd in line, about 1 min." } }), "You're 2nd in line, about 1 min.");
  console.log('Queue line: 1 assertion passed'); }
{ const m = await import('./pageData.mjs');
  assert.equal(m.COMPARE_EXAMPLES.length, 3); assert.equal(m.PORTFOLIO_EXAMPLES.length, 3); assert.equal(m.REPORT_EXAMPLES.report.length, 3);
  assert.equal(m.reportQuestion('Summarise in 5 points', 'Infosys Annual Report FY26'), 'Summarise Infosys Annual Report FY26 in 5 points');
  assert.equal(m.reportQuestion('What are the key limits in this policy?', 'Risk Management & Exposure Policy'), 'What are the key limits in the Risk Management & Exposure Policy?');
  console.log('Examples: 5 assertions passed'); }
