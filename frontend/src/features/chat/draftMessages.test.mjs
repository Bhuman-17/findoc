import assert from 'node:assert/strict';
import { applyDraft, finalizeDraft, discardDraft } from './draftMessages.mjs';

const base = [{ role: 'user', content: 'What was FY2025 revenue?' }];

// Empty first event adds nothing.
assert.equal(applyDraft(base, 'd1', { delta: '' }), base);

// First delta creates one draft message; later deltas extend it.
let m = applyDraft(base, 'd1', { delta: 'Revenue was ' });
assert.equal(m.length, 2);
assert.equal(m[1].draft, true);
m = applyDraft(m, 'd1', { delta: 'EUR 180mn ' });
assert.equal(m.length, 2);
assert.equal(m[1].content, 'Revenue was EUR 180mn ');

// Reset replaces the text (retry or redaction rewrote earlier output).
m = applyDraft(m, 'd1', { text: 'Revenue: ', reset: true });
assert.equal(m[1].content, 'Revenue: ');

// A different request's draft is independent.
const other = applyDraft(m, 'd2', { delta: 'Other ' });
assert.equal(other.length, 3);

// Final verified answer replaces the draft in place (no duplicate message).
const final = { role: 'assistant', content: 'Revenue was EUR 180mn [S1].', payload: { route: 'RAG' } };
const done = finalizeDraft(m, 'd1', final);
assert.equal(done.length, 2);
assert.equal(done[1], final);
assert.equal(done.some(x => x.draft), false);

// No draft shown (e.g. SQL route): the final answer is appended as before.
assert.equal(finalizeDraft(base, 'd1', final).length, 2);

// Errors remove the unverified draft.
assert.equal(discardDraft(m, 'd1').length, 1);
assert.equal(discardDraft(base, 'd1'), base);

// Inputs are never mutated.
assert.equal(base.length, 1);
console.log('Draft messages: 15 assertions passed');

// 2.6: a restatement is kept apart from the streamed text; later deltas fill the answer body.
let r = applyDraft(base, 'd9', { restate: true, text: 'Looking into: “revenue” — using the report.' });
assert.equal(r[1].content, '');
assert.equal(r[1].restatement, 'Looking into: “revenue” — using the report.');
r = applyDraft(r, 'd9', { delta: 'Revenue was ' });
assert.equal(r[1].content, 'Revenue was ');
assert.equal(r[1].restatement, 'Looking into: “revenue” — using the report.');
assert.equal(applyDraft(base, 'd9', { restate: true, text: ' ' }), base);
