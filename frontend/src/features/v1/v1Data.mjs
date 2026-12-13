// v1 shared logic (MASTER RUN 4, Phase 1): history grouping, motion rules, working-steps and agents-line text.
// Pure functions so the node test runner covers them; the React parts live next to this file.

const DAY = 86400000;

/** Today / This week / Older (pinned items first in their own group). `now` is injectable for tests. */
export function groupHistory(items, now = new Date()) {
  const start = new Date(now.getFullYear(), now.getMonth(), now.getDate()).getTime();
  const groups = [['Pinned', []], ['Today', []], ['This week', []], ['Older', []]];
  for (const it of items || []) {
    const t = it?.created_at ? new Date(it.created_at).getTime() : NaN;
    const g = it?.pinned ? 0 : Number.isNaN(t) ? 3 : t >= start ? 1 : t >= start - 6 * DAY ? 2 : 3;
    groups[g][1].push(it);
  }
  return groups.filter(([, list]) => list.length).map(([label, list]) => ({ label, items: list }));
}

const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
const DAYS = ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat'];

/** "12:40" today, "Thu" this week, "2 Nov" older: the small grey line under each history item. */
export function whenLabel(iso, now = new Date()) {
  if (!iso) return '';
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return '';
  const start = new Date(now.getFullYear(), now.getMonth(), now.getDate()).getTime();
  if (d.getTime() >= start) return `${String(d.getHours()).padStart(2, '0')}:${String(d.getMinutes()).padStart(2, '0')}`;
  if (d.getTime() >= start - 6 * DAY) return DAYS[d.getDay()];
  return `${d.getDate()} ${MONTHS[d.getMonth()]}${d.getFullYear() !== now.getFullYear() ? ` ${d.getFullYear()}` : ''}`;
}

/** Motion: one module, one set of timings. Entrance plays once; nothing animates for reduced motion, while a
 *  response streams, or for data with more than 200 points/rows. */
export const MOTION = { duration: 700, fast: 600, slow: 900, stagger: 60, easing: 'cubic-bezier(0.2, 0, 0, 1)', maxPoints: 200 };

export function shouldAnimate({ reduced = false, streaming = false, points = 0, played = false } = {}) {
  return !reduced && !streaming && !played && (points || 0) <= MOTION.maxPoints;
}

/** Recharts props for the chart entrance (bars grow, lines draw, pies sweep) under the same rules. */
export function chartMotion(opts = {}) {
  const on = shouldAnimate(opts);
  return { isAnimationActive: on, animationDuration: MOTION.duration, animationEasing: 'ease-out', animationBegin: 0 };
}

/** Working steps from the streamed stage events: earlier stages done, the latest one active, then the planned rest. */
export function stageSteps(events, planned = []) {
  const seen = [];
  for (const e of events || []) {
    const text = String(e?.label || e?.message || e?.text || e || '').trim();
    if (text && !seen.includes(text)) seen.push(text);
  }
  const rest = (planned || []).filter(p => !seen.includes(p));
  return [
    ...seen.map((label, i) => ({ label, state: i < seen.length - 1 ? 'done' : 'active' })),
    ...rest.map(label => ({ label, state: 'todo' })),
  ];
}

/** "Done by 4 agents · 9 s" + the names, from the job's agent list and elapsed seconds. */
export function agentsSummary(agents, seconds, extra = '') {
  const names = (agents || []).map(a => (typeof a === 'string' ? a : a?.name || a?.agent_name || a?.id)).filter(Boolean);
  const unique = [...new Set(names)];
  const time = Number.isFinite(seconds) ? (seconds >= 60 ? `${Math.floor(seconds / 60)} min ${Math.round(seconds % 60)} s` : `${Math.round(seconds)} s`) : '';
  const head = `Done by ${unique.length} agent${unique.length === 1 ? '' : 's'}${time ? ` · ${time}` : ''}${extra ? ` · ${extra}` : ''}`;
  return { head, names: unique.join(' · '), count: unique.length };
}

/** Page chip text: "p. 4", or "p. 7 chart (read from image)" for values read from a chart picture. */
export function pageChipText(page, { image = false, table = false } = {}) {
  if (page == null || page === '') return '';
  return `p. ${page}${table ? ' table' : ''}${image ? ' chart (read from image)' : ''}`;
}
