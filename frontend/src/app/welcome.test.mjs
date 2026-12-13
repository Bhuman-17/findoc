import assert from 'node:assert/strict';
import { STARTERS, greetingLine } from './welcome.mjs';
assert.equal(STARTERS.length, 4);
assert.equal(greetingLine(new Date(2026, 0, 1, 9)), 'Good morning');
assert.equal(greetingLine(new Date(2026, 0, 1, 14)), 'Good afternoon');
assert.equal(greetingLine(new Date(2026, 0, 1, 21)), 'Good evening');
assert.equal(greetingLine(new Date(2026, 0, 1, 2)), 'Hello');
console.log('Welcome: 5 assertions passed');
