// Pure helpers for Markets today, Compare companies and Portfolio check-up (unit-tested in Node).

export const NAV = [
  ['assistant', 'Ask FinDoc'],
  ['markets', 'Markets today'],
  ['board', 'Investment Board'],
  ['portfolio', 'Portfolio check-up'],
  ['compare', 'Compare companies'],
  ['dashboard', 'My reports'],
];

// Old tools kept in code but hidden (watchlist, 10-report peer benchmark, change detector).
export const FEATURES = { legacyPortfolioTools: false };

const finite = v => typeof v === 'number' && Number.isFinite(v);

export function inr(amount, { decimals } = {}) {
  if (!finite(amount)) return '—';
  const a = Math.abs(amount), sign = amount < 0 ? '−' : '';
  const trim = s => s.replace(/\.0+$/, '').replace(/(\.\d*?)0+$/, '$1');
  if (a >= 1e7) return `${sign}₹${(a / 1e7).toLocaleString('en-IN', { maximumFractionDigits: decimals ?? (a >= 1e10 ? 0 : 2) })} crore`;
  if (a >= 1e5) return `${sign}₹${trim((a / 1e5).toFixed(decimals ?? 2))} lakh`;
  return `${sign}₹${Math.round(a).toLocaleString('en-IN')}`;
}

export function num(v, digits = 2) {
  return finite(v) ? v.toLocaleString('en-IN', { minimumFractionDigits: digits, maximumFractionDigits: digits }) : '—';
}

export function pct(v, { sign = true, digits = 2 } = {}) {
  if (!finite(v)) return '—';
  return `${sign && v > 0 ? '+' : v < 0 ? '−' : ''}${Math.abs(v).toFixed(digits)}%`;
}

export const direction = v => (finite(v) ? (v > 0 ? 'up' : v < 0 ? 'down' : 'flat') : 'flat');
export const arrow = v => (finite(v) ? (v > 0 ? '▲' : v < 0 ? '▼' : '■') : '');

// Sector heat-map tile: stronger colour for a bigger move; text always says the number (colour is never the only cue).
export function heat(v) {
  if (!finite(v)) return 'heat-0';
  const step = Math.min(3, Math.ceil(Math.abs(v) / 0.75));
  return v >= 0 ? `heat-up-${step}` : `heat-down-${step}`;
}

// Join two {date|year, value} series into one chart table keyed by date/year.
export function mergeSeries(a = [], b = [], key = 'date') {
  const rows = new Map();
  for (const p of a || []) rows.set(p[key], { [key]: p[key], a: p.value });
  for (const p of b || []) rows.set(p[key], { ...(rows.get(p[key]) || { [key]: p[key] }), b: p.value });
  return [...rows.values()].sort((x, y) => String(x[key]).localeCompare(String(y[key])));
}

export function faceValue(row, side) {
  const v = row[side];
  if (!finite(v)) return '—';
  if (row.unit === '₹ cr') return `₹${Math.round(v).toLocaleString('en-IN')} cr`;
  if (row.unit === 'x') return `${v.toFixed(2)}x`;
  return `${v.toFixed(1)}%`;
}

// Mirrored bar widths (0-100) for a face-off row; negative values are drawn by magnitude.
export function faceWidths(row) {
  const a = Math.abs(finite(row.a) ? row.a : 0), b = Math.abs(finite(row.b) ? row.b : 0);
  const top = Math.max(a, b) || 1;
  return { a: Math.round(a / top * 100), b: Math.round(b / top * 100) };
}

// "Reliance ₹3 lakh, Titan 20, Asian Paints 10%" -> holdings rows (₹/lakh/crore = amount, % = weight, bare number = quantity).
export function parseTyped(text) {
  const out = [];
  for (const raw of String(text || '').split(/[\n;,]+/)) {
    const line = raw.trim();
    if (!line) continue;
    const m = line.match(/^(.*?)[\s:–-]+(₹|rs\.?|inr)?\s*([\d.,]+)\s*(lakh|lakhs|l|crore|crores|cr|k|%|shares?|units?|qty)?\s*$/i);
    if (!m || !m[1].trim()) { out.push({ name: line, error: 'Add an amount (₹), a quantity or a %.' }); continue; }
    const n = Number(m[3].replace(/,/g, ''));
    const unit = (m[4] || '').toLowerCase();
    const row = { name: m[1].trim() };
    if (unit === '%') row.pct = n;
    else if (/^(lakh|lakhs|l)$/.test(unit)) row.amount = n * 1e5;
    else if (/^(crore|crores|cr)$/.test(unit)) row.amount = n * 1e7;
    else if (unit === 'k') row.amount = n * 1e3;
    else if (m[2]) row.amount = n;
    else row.quantity = n;
    out.push(row);
  }
  return out;
}

export function holdingText(h) {
  if (h.amount != null) return `${h.name} ${inr(h.amount)}`;
  if (h.pct != null) return `${h.name} ${h.pct}%`;
  if (h.quantity != null) return `${h.name} ${h.quantity}`;
  return h.name;
}

// Page-job helpers.
export const terminal = status => ['completed', 'failed', 'stopped'].includes(status);
export function currentLine(job) {
  if (!job) return '';
  if (job.status === 'stopped') return 'Stopped.';
  if (job.status === 'queued') return job.queue?.text || 'Waiting for your turn…';
  if (job.status === 'failed') return job.errors?._job || 'Something went wrong.';
  if (job.status === 'completed') return '';
  return job.current || 'Starting…';
}
export const elapsed = s => (finite(s) ? (s < 60 ? `${Math.round(s)} s` : `${Math.floor(s / 60)} min ${Math.round(s % 60)} s`) : '');

// Score band for the health ring.
export const scoreBand = s => (!finite(s) ? 'info' : s >= 80 ? 'green' : s >= 60 ? 'amber' : 'red');

// Policy documents never appear in the Compare pickers.
export const companyReports = (docs = []) => docs.filter(d => d.kind !== 'policy' && !/educational policy/i.test(d.company_name || ''));

export const docName = d => d?.display_name || d?.company_name || d?.filename || 'Document';

// Words appear one by one (text streaming) – returns the visible prefix for step n.
export function streamed(text, n) {
  const words = String(text || '').split(/(\s+)/);
  return words.slice(0, Math.max(0, n) * 2).join('');
}

// Portfolio -> Investment Board hand-off text. The Board reads the first rupee figure as the amount and takes at
// most five companies, so: the total first, the five largest holdings by name, the rest as "N smaller holdings".
export function rebalanceText({ risk = 'medium', total = 0, holdings = [], extra = 0 }) {
  const sorted = [...holdings].sort((a, b) => (b.weight || 0) - (a.weight || 0));
  const named = sorted.slice(0, 5).map(h => h.label);
  const rest = sorted.slice(5);
  const restPct = rest.reduce((s, h) => s + (h.weight || 0), 0);
  const list = named.length > 1 ? `${named.slice(0, -1).join(', ')} and ${named[named.length - 1]}` : named[0] || '';
  const tail = rest.length ? `, plus ${rest.length} smaller holding${rest.length > 1 ? 's' : ''} (${restPct.toFixed(0)}%)` : '';
  if (extra > 0 && total > 0) return `Rebalance my ${risk}-risk portfolio: ${inr(total + extra)} in total (${inr(total)} held now plus ${inr(extra)} new money) across ${list}${tail}.`;
  if (total > 0) return `Rebalance my ${risk}-risk portfolio worth ${inr(total)} across ${list}${tail}.`;
  return `Rebalance my ${risk}-risk portfolio across ${list}${tail}.`;
}

// "What changed" tile: rates (growth, margins, %) change in percentage points, money is shown as ₹ crore / lakh.
export function changeTile(t) {
  const rate = t.unit === '%' || /growth|margin|return on|roe|roa|ratio|conversion|intensity/i.test(t.label || '');
  const money = v => (t.unit === '₹ cr' ? `₹${Math.round(v).toLocaleString('en-IN')} cr` : inr(v));
  const show = v => (!finite(v) ? '—' : rate ? `${v.toFixed(1)}%` : money(v));
  let change = '—', dir = 'flat';
  if (finite(t.after) && finite(t.before)) {
    const d = rate ? t.after - t.before : (t.before ? (t.after / t.before - 1) * 100 : null);
    if (finite(d)) { dir = d > 0 ? 'up' : d < 0 ? 'down' : 'flat'; change = rate ? `${d >= 0 ? '+' : '−'}${Math.abs(d).toFixed(1)} pts` : pct(d, { digits: 1 }); }
  }
  return { value: show(t.after), was: show(t.before), change, dir };
}

// One-click examples (MASTER RUN 3, task 3). Ask FinDoc and Investment Board keep their own examples.
export const COMPARE_EXAMPLES = [['TCS', 'Infosys'], ['HDFC Bank', 'ICICI Bank'], ['Maruti Suzuki', 'Tata Motors']];
export const PORTFOLIO_EXAMPLES = [['beginner', 'Beginner: 3 large caps'], ['it-heavy', 'IT-heavy'], ['balanced', 'Balanced: stocks + funds + gold ETF']];
export const REPORT_EXAMPLES = {
  report: ['Summarise in 5 points', 'What are the biggest risks?', 'How did profit change from last year?'],
  policy: ['What are the key limits in this policy?'],
};
// The chip label stays short; the question sent names the open report so the answer is about it.
export function reportQuestion(label, name) {
  const n = name || 'this report';
  return { 'Summarise in 5 points': `Summarise ${n} in 5 points`, 'What are the biggest risks?': `What are the biggest risks in ${n}?`,
    'How did profit change from last year?': `How did profit change from last year in ${n}?`,
    'What are the key limits in this policy?': `What are the key limits in the ${n}?` }[label] || label;
}
