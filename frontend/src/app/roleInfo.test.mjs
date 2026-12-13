import assert from 'node:assert/strict';
import { roleInfo } from './roleInfo.mjs';
assert.equal(roleInfo({ role: 'Admin' }).label, 'Admin');
assert.equal(roleInfo({ is_admin: true, role: 'user' }).label, 'Admin');
assert.equal(roleInfo({ role: 'Reviewer' }).label, 'Reviewer');
assert.equal(roleInfo({ role: 'USER' }).label, 'Analyst');
assert.equal(roleInfo(null).label, 'Analyst');
console.log('Role badges: 5 assertions passed');
