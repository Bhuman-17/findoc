import assert from 'node:assert/strict';
import { groupHistory, whenLabel, shouldAnimate, chartMotion, stageSteps, agentsSummary, pageChipText, MOTION } from './v1Data.mjs';

let n = 0;
const ok = (a, b) => { assert.deepEqual(a, b); n += 1; };
const now = new Date(2026, 10, 14, 15, 0);           // Sat 14 Nov 2026, 15:00 local
const at = (d, h = 10, m = 5) => new Date(2026, 10, d, h, m).toISOString();

const g = groupHistory([
  { id: 'a', created_at: at(14) }, { id: 'b', created_at: at(12) }, { id: 'c', created_at: at(2) },
  { id: 'p', created_at: at(1), pinned: true }, { id: 'x' },
], now);
ok(g.map(x => [x.label, x.items.map(i => i.id)]), [['Pinned', ['p']], ['Today', ['a']], ['This week', ['b']], ['Older', ['c', 'x']]]);
ok(groupHistory([], now), []);

ok(whenLabel(at(14, 12, 40), now), '12:40');
ok(whenLabel(at(12), now), 'Thu');
ok(whenLabel(at(2), now), '2 Nov');
ok(whenLabel(new Date(2025, 9, 27).toISOString(), now), '27 Oct 2025');
ok(whenLabel(null, now), '');

ok(shouldAnimate({}), true);
ok(shouldAnimate({ reduced: true }), false);
ok(shouldAnimate({ streaming: true }), false);
ok(shouldAnimate({ played: true }), false);
ok(shouldAnimate({ points: 200 }), true);
ok(shouldAnimate({ points: 201 }), false);
ok(chartMotion({ points: 500 }).isAnimationActive, false);
ok(MOTION.duration >= 600 && MOTION.duration <= 900, true);

ok(stageSteps([{ label: 'Finding the segment table' }, 'Reading rows (p. 6)', { message: 'Reading rows (p. 6)' }], ['Ranking', 'Checking']),
  [{ label: 'Finding the segment table', state: 'done' }, { label: 'Reading rows (p. 6)', state: 'active' },
   { label: 'Ranking', state: 'todo' }, { label: 'Checking', state: 'todo' }]);
ok(stageSteps([], ['Checking']), [{ label: 'Checking', state: 'todo' }]);

ok(agentsSummary([{ name: 'Fundamental' }, 'Critic', { agent_name: 'Critic' }], 9.4).head, 'Done by 2 agents · 9 s');
ok(agentsSummary(['A'], 100, '21 skills used').head, 'Done by 1 agent · 1 min 40 s · 21 skills used');
ok(agentsSummary(['Fundamental', 'Critic'], 3).names, 'Fundamental · Critic');

ok(pageChipText(4), 'p. 4');
ok(pageChipText(7, { image: true }), 'p. 7 chart (read from image)');
ok(pageChipText(4, { table: true }), 'p. 4 table');
ok(pageChipText(null), '');

console.log(`v1 shared logic: ${n} assertions passed`);
