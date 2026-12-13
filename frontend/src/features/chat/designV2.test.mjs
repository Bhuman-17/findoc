import assert from 'node:assert/strict';
import { answeredIn, boxedKind, documentQuotes, groupConversations, initial, splitHeadline, statusPill } from './designV2.mjs';

let passed = 0;
const check = (name, fn) => { fn(); passed += 1; };

check('headline: first sentence with its citation tags', () => {
  const r = splitHeadline('ICICI Bank trades at about twice HDFC Bank: ₹1,570.00 against ₹808.70 [M1][M2]. A higher price is not dearer [C1].');
  assert.equal(r.headline, 'ICICI Bank trades at about twice HDFC Bank: ₹1,570.00 against ₹808.70 [M1][M2].');
  assert.equal(r.rest, 'A higher price is not dearer [C1].');
});
check('headline: decimals and ratios do not end the sentence', () => {
  const r = splitHeadline('The gap is 1.94× and 94.14% higher [C1]. Next.');
  assert.equal(r.headline, 'The gap is 1.94× and 94.14% higher [C1].');
});
check('headline: lists, tables and multi-line first paragraphs are left alone', () => {
  assert.equal(splitHeadline('- one\n- two').headline, '');
  assert.equal(splitHeadline('| a | b |\n|---|---|').headline, '');
  assert.equal(splitHeadline('Line one\nline two').headline, '');
});
check('headline: rest keeps later paragraphs', () => {
  const r = splitHeadline('Your EMI would be about ₹43,391 a month [C1].\n\n- Prepaying shortens the loan.');
  assert.equal(r.rest, '- Prepaying shortens the loan.');
});
check('headline: a lone opening bullet is the direct answer', () => {
  const r = splitHeadline('- The report flags customer concentration as the main risk [S2].\n\n1. First point.\n2. Second point.');
  assert.equal(r.headline, 'The report flags customer concentration as the main risk [S2].');
  assert.equal(r.rest, '1. First point.\n2. Second point.');
  assert.equal(splitHeadline('- one\n- two').headline, '');
});
check('headline: p.a. and lower-case continuations do not end the sentence', () => {
  const r = splitHeadline('EMI = ₹43,391 per month for a ₹50,00,000 loan at 8.5% p.a. over 20 years [C1].\n\n- Monthly EMI.');
  assert.equal(r.headline, 'EMI = ₹43,391 per month for a ₹50,00,000 loan at 8.5% p.a. over 20 years [C1].');
});
check('answered in: seconds from audit latency, none for greetings', () => {
  assert.equal(answeredIn({ route: 'HYBRID', audit: { latency_ms: 9812 } }), 'Answered in 9.8 s');
  assert.equal(answeredIn({ route: 'HYBRID', audit: { latency_ms: 6240 } }), 'Answered in 6.2 s');
  assert.equal(answeredIn({ route: 'CHAT', audit: { latency_ms: 900 } }), '');
});
check('boxed: off-topic vs safety', () => {
  assert.equal(boxedKind({ route: 'GUARDRAIL', audit: { guardrail: { reason: 'OUT_OF_SCOPE: sports' } } }), 'outside');
  assert.equal(boxedKind({ route: 'GUARDRAIL', audit: { guardrail: { reason: 'SECURITY_POLICY_OVERRIDE: x' } } }), 'safety');
  assert.equal(boxedKind({ route: 'HYBRID' }), null);
});
check('status pill: each answer type', () => {
  const live = { route: 'HYBRID', cards: [{ type: 'comparison' }], citations: [{ source_type: 'MCP' }, { source_type: 'MCP' }, { source_type: 'CALCULATION' }] };
  assert.deepEqual(statusPill(live), { tone: 'live', label: 'Live prices · 3 sources' });
  assert.equal(statusPill({ route: 'HYBRID', cards: [{ type: 'calc' }], citations: [{ source_type: 'CALCULATION' }] }).label, 'Exact calculation');
  assert.equal(statusPill({ route: 'HYBRID', citations: [{ source_type: 'DOCUMENT', document_id: 'a' }, { source_type: 'DOCUMENT', document_id: 'a' }] }).label, 'Your document · 2 passages');
  assert.equal(statusPill({ route: 'HYBRID', citations: [{ source_type: 'DOCUMENT', document_id: 'a' }, { source_type: 'DOCUMENT', document_id: 'b' }] }).label, '2 documents · 2 passages');
  assert.equal(statusPill({ route: 'HYBRID', audit: { agent: { answer_kind: 'general-knowledge' } } }).label, 'Explanation · no live data used');
  assert.equal(statusPill({ route: 'HYBRID', cards: [{ type: 'news' }], citations: [{ source_type: 'WEB' }] }).label, 'News · 1 source');
  assert.equal(statusPill({ route: 'GUARDRAIL', audit: { guardrail: { reason: 'OUT_OF_SCOPE' } } }).label, 'Outside FinDoc');
  assert.equal(statusPill({ route: 'CHAT' }), null);
});
check('recent chats grouped Today / Yesterday / Last 7 days / Older', () => {
  const now = new Date(2026, 10, 12, 15, 0);
  const at = (d, h = 10) => new Date(2026, 10, d, h).toISOString();
  const groups = groupConversations([
    { conversation_id: 'a', updated_at: at(12) }, { conversation_id: 'b', updated_at: at(11) },
    { conversation_id: 'c', updated_at: at(7) }, { conversation_id: 'd', updated_at: at(1) }, { conversation_id: 'e', updated_at: at(12, 14) },
  ], now);
  assert.deepEqual(groups.map(g => [g.label, g.items.map(i => i.conversation_id)]),
    [['Today', ['e', 'a']], ['Yesterday', ['b']], ['Last 7 days', ['c']], ['Older', ['d']]]);
});
check('avatar initial', () => {
  assert.equal(initial('test.a@findoc.test'), 'T');
  assert.equal(initial(''), '?');
});
console.log(`Design v2 answer and sidebar logic: ${passed} assertions passed`);
check('document quotes: cited pages only, deduplicated, trimmed', () => {
  const q = documentQuotes({ citations: [
    { citation_id: 'S1', source_type: 'DOCUMENT', title: 'Northwind.pdf', page_number: 42, document_id: 'd1', excerpt: ' Our top three customers\n accounted for 38% ' },
    { citation_id: 'S2', source_type: 'DOCUMENT', title: 'Northwind.pdf', page_number: 42, document_id: 'd1', excerpt: 'dup' },
    { citation_id: 'M1', source_type: 'MCP', title: 'Quote', excerpt: 'x' },
    { citation_id: 'S3', source_type: 'DOCUMENT', title: 'Northwind.pdf', page_number: 57, document_id: 'd1', excerpt: 'y'.repeat(400) }] });
  assert.deepEqual(q.map(x => [x.id, x.page]), [['S1', 42], ['S3', 57]]);
  assert.equal(q[0].excerpt, 'Our top three customers accounted for 38%');
  assert.equal(q[1].excerpt.length, 358);
});
console.log(`Design v2 document quotes: ok`);

{
  // Never "Live data · 0 sources" (live bug 2026-11-12); price-history answers say what they are.
  assert.equal(statusPill({ route: 'MCP', cards: [{ type: 'series' }], citations: [{ source_type: 'MCP' }] }).label, 'Price history · 1 source');
  assert.equal(statusPill({ route: 'HYBRID', cards: [{ type: 'history' }], citations: [] }).label, 'Price history');
  assert.ok(!/0 sources/.test(statusPill({ route: 'HYBRID', cards: [{ type: 'quote' }], citations: [] }).label));
  console.log('Status pill matches sources: 3 assertions passed');
}

{
  // B-15 (v1.1): a comparison computed from figures in the user's reports is not "Live data".
  const sql = n => Array.from({ length: n }, () => ({ source_type: 'SQL' }));
  assert.equal(statusPill({ route: 'SQL', citations: sql(6) }).label, 'From your reports · 6 sources');
  assert.equal(statusPill({ route: 'HYBRID', citations: [...sql(2), { source_type: 'DOCUMENT', document_id: 'a' }] }).label, 'Your document · 3 passages');
  assert.equal(statusPill({ route: 'HYBRID', citations: [...sql(2), { source_type: 'MCP' }] }).label, 'Live data · 3 sources');
  console.log('Report-figure pill (B-15): 3 assertions passed');
}

{
  const { excerptBlocks } = await import('./designV2.mjs');
  const b = excerptBlocks('Segment results\n|Segment|FY2025|FY2024|\n|-|-|-|\n|Foods|960|830|\n|Home Care|2,210|2,140|\nFoods grew fastest.');
  assert.deepEqual(b.map(x => x.type), ['text', 'table', 'text']);
  assert.deepEqual(b[1].rows, [['Segment', 'FY2025', 'FY2024'], ['Foods', '960', '830'], ['Home Care', '2,210', '2,140']]);
  assert.deepEqual(excerptBlocks('plain text only'), [{ type: 'text', text: 'plain text only' }]);
  console.log('Evidence excerpt tables (B-20): 3 assertions passed');
}
