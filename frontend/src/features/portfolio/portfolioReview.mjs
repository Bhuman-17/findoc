// Pure helpers for the Portfolio Review screen and chat card.
export const COLORS = ['#4C7DFF', '#F2A65A', '#7FD1B9', '#B79CFF', '#E07A7A', '#8FB3C9', '#D6C27A', '#6FA8DC'];

export function allocationSlices(review, max = 7) {
  const rows = (review?.holdings || []).filter(h => Number.isFinite(h.allocation_pct)).sort((a, b) => b.allocation_pct - a.allocation_pct);
  const top = rows.slice(0, max).map(h => ({ name: h.asset, value: Math.round(h.allocation_pct * 100) / 100 }));
  const rest = rows.slice(max).reduce((s, h) => s + h.allocation_pct, 0);
  if (rest > 0) top.push({ name: 'Other listed', value: Math.round(rest * 100) / 100 });
  const listed = Number(review?.listed_pct) || 0;
  if (listed < 99.5) top.push({ name: 'Not in the data', value: Math.round((100 - listed) * 100) / 100, missing: true });
  return top;
}

export function kpis(review) {
  if (!review?.portfolio) return [];
  const p = review.portfolio;
  const limit = review.checks?.[0]?.issuer_limit_pct;
  return [
    { label: 'Total value', value: p.total_value != null ? formatCrore(p.total_value) : 'Not given', note: p.benchmark ? `Benchmark ${p.benchmark}` : 'No benchmark given' },
    { label: 'Risk category', value: p.risk_category || 'Not rated', note: limit != null ? `Single-company limit ${limit}%` : '' },
    { label: 'Policy breaches', value: String(review.breaches ?? 0), note: review.breaches ? 'Holdings over their limit' : 'None on the listed data', tone: review.breaches ? 'warn' : 'ok' },
    { label: 'Human review', value: review.needs_human_review ? 'Required' : 'Not required', note: 'Never auto-approved', tone: review.needs_human_review ? 'warn' : 'ok' },
  ];
}

export function formatCrore(value) {
  const n = Number(value);
  if (!Number.isFinite(n)) return '—';
  if (n >= 1e7) return `₹${(n / 1e7).toLocaleString('en-IN', { maximumFractionDigits: 2 })} cr`;
  if (n >= 1e5) return `₹${(n / 1e5).toLocaleString('en-IN', { maximumFractionDigits: 2 })} lakh`;
  return `₹${n.toLocaleString('en-IN')}`;
}

export function checkLabel(check) {
  const over = Number(check.allocation_pct) - Number(check.issuer_limit_pct ?? check.limit_pct);
  return check.issuer_limit_breached ?? check.breached ? `Over by ${over.toFixed(1)} pts` : 'Within limit';
}

// Readable names for the seven policy documents (internal ids are never shown to customers).
const POLICY_NAMES = {
  'capstone-policy-01': 'Investment Strategy & Allocation Guide', 'capstone-policy-02': 'Risk Management & Exposure Policy',
  'capstone-policy-03': 'Regulatory Compliance Policy', 'capstone-policy-04': 'Market Analysis & Research Guide',
  'capstone-policy-05': 'Portfolio Monitoring Guide', 'capstone-policy-06': 'Basel III Risk Summary',
  'capstone-policy-07': 'Investment Risk Assessment Framework',
};
export function policyName(id, pages) {
  const name = POLICY_NAMES[id] || 'Investment policy';
  const list = (Array.isArray(pages) ? pages : [pages]).filter(p => p !== undefined && p !== null && p !== '');
  return list.length ? `${name}, ${list.length > 1 ? 'pp.' : 'p.'} ${list.join('–')}` : name;
}
