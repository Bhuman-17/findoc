// Pure helpers for the Investment Board v2 screens (tested in boardV2Data.test.mjs).

export const AGENT_NAMES = {
  manager: 'Portfolio Manager', market: 'Market & Technical', fundamental: 'Fundamental', research: 'Financial Research (web)',
  macro: 'Macro & Fixed Income', mutual_fund: 'Mutual Fund & ETF', document_quality: 'Document Intelligence',
  risk: 'Risk & Stress', portfolio: 'Portfolio & Allocation', planning: 'Financial Planning',
  compliance: 'Compliance & Policy', critic: 'Critic / Quality Reviewer',
};

// Waves as on artboard 1; `optional` agents show as "Not needed" in their wave when the plan skipped them.
export const WAVES = [
  { id: 'plan', title: 'MANAGER · PLAN', optional: [] },
  { id: 'gather', title: 'WAVE 1 · GATHER DATA (side by side)', optional: ['market', 'fundamental', 'research', 'macro', 'document_quality', 'mutual_fund'] },
  { id: 'analyse', title: 'WAVE 2 · ANALYSE (side by side)', optional: ['risk', 'portfolio', 'planning'] },
  { id: 'check', title: 'WAVE 3 · CHECK', optional: ['compliance'] },
];

export function agentState(agent, progress, plan, runStatus) {
  if (plan?.not_needed?.includes(agent)) return { cls: 'off', label: 'Not needed' };
  const p = (progress || {})[agent] || {};
  const secs = p.elapsed_ms != null ? `${Math.max(1, Math.round(p.elapsed_ms / 1000))} s` : '';
  if (agent === 'manager') return p.status === 'done' ? { cls: 'done', label: 'Done' } : { cls: 'done', label: 'Planned' };
  if (['done'].includes(p.status)) return { cls: 'done', label: `Done${secs ? ` · ${secs}` : ''}` };
  if (p.status === 'limited') return { cls: 'limited', label: `Done with gaps${secs ? ` · ${secs}` : ''}` };
  if (p.status === 'skipped') return { cls: 'off', label: 'Skipped' };
  if (p.status === 'failed') return { cls: 'failed', label: 'Could not finish' };
  if (['paused', 'cancelled', 'failed'].includes(runStatus)) return { cls: 'off', label: 'Stopped' };
  if (p.status === 'started' || p.status === 'waiting') return p.status === 'started' ? { cls: 'busy', label: 'Working…' } : { cls: 'wait', label: 'Waiting' };
  return { cls: 'wait', label: 'Waiting' };
}

export function elapsedLabel(seconds) {
  const s = Math.max(0, Math.round(Number(seconds) || 0));
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}`;
}

// ₹ with Indian digit grouping: 1000000 -> "₹10,00,000".
export function inr(value) {
  const n = Number(value);
  if (!Number.isFinite(n)) return '—';
  return `₹${Math.round(n).toLocaleString('en-IN')}`;
}

// People say "₹10 lakh" / "₹1.2 crore".
export function lakh(value) {
  const n = Number(value);
  if (!Number.isFinite(n)) return '—';
  if (n >= 1e7) return `₹${trim(n / 1e7)} crore`;
  if (n >= 1e5) return `₹${trim(n / 1e5)} lakh`;
  return inr(n);
}
const trim = v => (Math.round(v * 100) / 100).toString();

export function ratingClass(rating) {
  return { Strong: 's', Low: 's', Fair: 'f', Medium: 'f', Weak: 'w', High: 'w' }[rating] || 'u';
}

// Rows already joined on date by the server; drop rows where fewer than two series have a value.
export function rebasedSeries(rows) {
  return (Array.isArray(rows) ? rows : []).filter(r => Object.keys(r).filter(k => k !== 'date').length >= 1);
}

export function understoodChips(u, request) {
  if (!u) return [];
  const chips = [];
  if (u.amount) chips.push(`Amount ${inr(u.amount)}`);
  if (u.monthly) chips.push(`${inr(u.monthly)} a month`);
  if (u.months) chips.push(`${Math.round(u.months / 12 * 10) / 10} years`);
  if (u.risk) chips.push(`${u.risk[0].toUpperCase()}${u.risk.slice(1)} risk`);
  if (u.companies?.length) chips.push(u.companies.join(' · '));
  if (u.funds?.length) chips.push(u.funds.join(' · '));
  if (u.sources) chips.push(`Sources: ${u.sources}`);
  if (u.documents?.length) chips.push(`${u.documents.length} report${u.documents.length > 1 ? 's' : ''} attached`);
  return chips;
}

export const isV2 = run => run?.request?._engine === 'v2' || run?.state?.engine === 'v2';
