import assert from 'node:assert/strict';
import { cleanAnswer, citationMarkdown, friendlyStatus, sourceTitles } from './answerText.mjs';

const raw = 'Direct answer\n\nICICI is 1.97× HDFC [E2], [E1], [C1].\n\nKey numbers\n\n- HDFC 796.10 [M1]\n\n2–4 concise insights\n\n1. Gap [C1]\n\nSources\n\n- HDFC quote [M1]';
const clean = cleanAnswer(raw);
assert.ok(!/Direct answer|Key numbers|insights|Sources/i.test(clean), clean);
assert.ok(clean.startsWith('ICICI is 1.97×'));
assert.ok(!/Calculation/.test(cleanAnswer('Gap is 761.30 [C1].\n\nCalculation/Details (from provided evidence):\n\n- Difference = 761.30 [C1]')));
assert.equal(citationMarkdown('Gap [M1, M2] and [C1]'), 'Gap [M1](#cite-M1)[M2](#cite-M2) and [C1](#cite-C1)');
assert.equal(citationMarkdown('x [M1], [M1] y'), 'x [M1](#cite-M1) y');
assert.equal(citationMarkdown('see [link](https://a.b) and [Note]'), 'see [link](https://a.b) and [Note]');
assert.equal(friendlyStatus({route: 'CHAT', audit: {agent: {answer_kind: 'conversation'}}}), null);
assert.equal(friendlyStatus({route: 'HYBRID', citations: [{citation_id: 'C1', source_type: 'CALCULATION'}]}).label, 'Exact calculation');
assert.equal(friendlyStatus({route: 'HYBRID', citations: [{source_type: 'MCP'}, {source_type: 'WEB'}]}).label, 'Live data · 2 sources');
assert.equal(friendlyStatus({route: 'RAG', citations: [{source_type: 'DOCUMENT'}]}).label, 'From your documents · 1 source');
assert.deepEqual(sourceTitles({citations: [{citation_id: 'M1', title: 'Alpha Vantage'}]}), {M1: 'Alpha Vantage'});
console.log('Answer text: 11 assertions passed');
import { copyText, sourceChips } from './answerText.mjs';
{
  const live = "ICICI is about twice HDFC [M1][M2].\n\n- Percent higher: +94.14% (period n/a) [C1]\n\nWhat’s missing / limits:\n\n- No earnings.\n\nSources: [M2] [M1] [C1]";
  const c = cleanAnswer(live);
  assert.ok(!/Sources|period n\/a|missing/i.test(c), c);
  assert.ok(c.includes('No earnings.'));
  assert.equal(cleanAnswer('Limits on SIP are 5%.'), 'Limits on SIP are 5%.');
  assert.equal(copyText('Gap is ₹761 [C1], [M1].\n\nSources: [M1]'), 'Gap is ₹761.');
  const chips = sourceChips({citations: [{citation_id: 'M1', title: 'Alpha Vantage · HDFC Bank (HDFCBANK.BSE, BSE)', source_type: 'MCP'},
    {citation_id: 'M1', title: 'dup'}, {citation_id: 'C1', title: 'FinDoc calculator · PRICE COMPARISON', source_type: 'CALCULATION'},
    {citation_id: 'W1', title: 'Mint', source_ref: 'https://www.livemint.com/a', source_type: 'WEB'}, {citation_id: 'W2', source_ref: 'javascript:x', source_type: 'WEB'}]});
  assert.deepEqual(chips.map(c => c.id), ['M1', 'C1', 'W1', 'W2']);
  assert.equal(chips[1].title, 'FinDoc calculator');
  assert.equal(chips[2].url, 'https://www.livemint.com/a');
  assert.equal(chips[3].url, null);
  console.log('Answer text (release 11): 9 assertions passed');
}
assert.equal(sourceChips({citations: [{citation_id: 'M1', title: 'Alpha Vantage · HDFC Bank (HDFCBANK.BSE, BSE)'}]})[0].title, 'Alpha Vantage · HDFC Bank');
