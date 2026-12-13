// My reports v1 (MASTER RUN 4, 1.6): document kinds, filters, the 5-point summary and key numbers, built only from
// figures the backend extracted (each with its page). A number that is not in the document is never shown as 0.

export const STANDARD_METRICS = ['Revenue', 'EBITDA', 'EBITDA margin', 'Net profit', 'EPS', 'Operating cash flow', 'Total debt', 'Return on equity'];
const ALIASES = {
  revenue: 'Revenue', 'revenue from operations': 'Revenue', 'total revenue': 'Revenue', 'total income': 'Revenue', sales: 'Revenue',
  ebitda: 'EBITDA', 'ebitda margin': 'EBITDA margin', 'operating margin': 'EBITDA margin',
  'net profit': 'Net profit', 'net income': 'Net profit', pat: 'Net profit', 'profit after tax': 'Net profit', 'consolidated net profit': 'Net profit',
  eps: 'EPS', 'earnings per share': 'EPS', 'basic eps': 'EPS', 'diluted eps': 'EPS',
  'operating cash flow': 'Operating cash flow', 'cash from operations': 'Operating cash flow',
  'total debt': 'Total debt', borrowings: 'Total debt', 'return on equity': 'Return on equity', roe: 'Return on equity',
};
export const canonMetric = name => ALIASES[String(name || '').trim().toLowerCase()] || String(name || '').trim();

export function docType(doc) {
  if (!doc) return 'other';
  if (doc.kind === 'policy') return 'policy';
  const text = `${doc.display_name || ''} ${doc.filename || ''}`;
  if (/annual\s*report|\bAR\s?FY|integrated report/i.test(text)) return 'annual';
  if (/result|quarter|\bQ[1-4]\b|press[_\s-]?release|earnings/i.test(text)) return 'results';
  return doc.company_name ? 'results' : 'other';
}
export const TYPE_LABEL = { results: 'Quarterly results', annual: 'Annual report', policy: 'Policy', other: 'Other' };
export const TYPE_SHORT = { results: 'Results', annual: 'Annual', policy: 'Policy', other: 'Other' };

const MONTHS = ['january', 'february', 'march', 'april', 'may', 'june', 'july', 'august', 'september', 'october', 'november', 'december'];
const SHORT = ['JAN', 'FEB', 'MAR', 'APR', 'MAY', 'JUN', 'JUL', 'AUG', 'SEP', 'OCT', 'NOV', 'DEC'];

/** "Quarter ended 30th June 2026" -> "APR–JUN 2026"; a fiscal year -> "FY26"; nothing known -> ''. */
export function periodBadge(period, year) {
  const text = String(period || '');
  const m = text.match(/quarter\s+ended\s+\d{1,2}(?:st|nd|rd|th)?\s+([a-z]+)\s+(\d{4})/i);
  if (m) {
    const end = MONTHS.indexOf(m[1].toLowerCase());
    if (end >= 0) return `${SHORT[(end + 10) % 12]}–${SHORT[end]} ${m[2]}`;
  }
  const fy = text.match(/\bFY\s?'?(\d{2,4})\b/i);
  if (fy) return `FY${fy[1].slice(-2)}`;
  return year ? `FY${String(year).slice(-2)}` : '';
}

export function filterDocs(docs, query = '', filter = 'all') {
  const q = query.trim().toLowerCase();
  return (docs || []).filter(d => {
    const t = docType(d);
    if (filter === 'results' && t !== 'results') return false;
    if (filter === 'annual' && t !== 'annual') return false;
    if (filter === 'policies' && t !== 'policy') return false;
    return !q || `${d.display_name || ''} ${d.company_name || ''} ${d.filename || ''}`.toLowerCase().includes(q);
  });
}

export function groupDocs(docs) {
  return [
    { label: 'Company reports', items: (docs || []).filter(d => docType(d) !== 'policy') },
    { label: 'Policies', items: (docs || []).filter(d => docType(d) === 'policy') },
  ].filter(g => g.items.length);
}

/** Status line under a document: Ready / Reading n% / Could not read. */
export function docStatus(doc, job) {
  if (job && (job.document_uid === doc.document_id || job.document_id === doc.document_id) && !['completed', 'failed'].includes(job.status)) {
    return { state: 'reading', pct: Math.max(1, Math.min(99, Math.round(job.progress || 0))) };
  }
  if (doc.status === 'failed' || doc.status === 'error') return { state: 'failed' };
  if (doc.status && !['processed', 'ready', 'completed', 'indexed'].includes(doc.status)) return { state: 'reading', pct: null };
  return { state: 'ready' };
}

const crore = v => `₹${(v / 1e7).toLocaleString('en-IN', { maximumFractionDigits: v >= 1e10 ? 0 : 1 })} cr`;
export function formatMetric(m) {
  const v = Number(m?.value);
  if (!Number.isFinite(v)) return m?.source_display || '—';
  const unit = String(m.unit || '').toUpperCase();
  if (unit === '%' || /margin|return on/i.test(m.metric || '')) return `${v.toFixed(1)}%`;
  if (unit === 'INR' && Math.abs(v) >= 1e7) return crore(v);
  if (unit === 'INR') return `₹${v.toLocaleString('en-IN', { maximumFractionDigits: 2 })}`;
  return `${v.toLocaleString('en-IN', { maximumFractionDigits: 2 })}${unit && unit !== 'COUNT' ? ` ${m.unit}` : ''}`;
}

/** Key numbers found: one tile per standard metric present (latest year), with prior value and change when the report has it. */
export function keyNumbers(metrics) {
  const by = new Map();
  for (const m of metrics || []) {
    const name = canonMetric(m?.metric);
    if (!m || !STANDARD_METRICS.includes(name) || !Number.isFinite(Number(m.value))) continue;
    (by.get(name) || by.set(name, []).get(name)).push(m);
  }
  const out = [];
  for (const name of STANDARD_METRICS) {
    const list = (by.get(name) || []).slice().sort((a, b) => (b.year || 0) - (a.year || 0) || (a.derived ? 1 : 0) - (b.derived ? 1 : 0));
    if (!list.length) continue;
    const cur = list[0];
    const prior = list.find(x => (x.year || 0) < (cur.year || 0));
    const pctMetric = String(cur.unit || '') === '%' || /margin|return on/i.test(name);
    const change = prior && Number(prior.value) !== 0
      ? (pctMetric ? { value: Number(cur.value) - Number(prior.value), unit: 'pts' } : { value: (Number(cur.value) / Number(prior.value) - 1) * 100, unit: '%' })
      : null;
    out.push({ name, value: formatMetric({ ...cur, metric: name }), page: cur.page ?? null, period: cur.period || '', change,
      prior: prior ? formatMetric({ ...prior, metric: name }) : null });
  }
  return out;
}

export const missingMetrics = metrics => {
  const found = new Set(keyNumbers(metrics).map(k => k.name));
  return STANDARD_METRICS.filter(n => !found.has(n));
};

/** "In 5 points": the found key numbers in plain words, each with its page; fewer than 5 when the report has fewer. */
export function fivePoints(metrics, flags = []) {
  const points = keyNumbers(metrics).map(k => ({
    text: `${k.name} ${k.value}${k.change ? `, ${k.change.value >= 0 ? 'up' : 'down'} ${Math.abs(k.change.value).toFixed(1)}${k.change.unit === 'pts' ? ' points' : '%'}${k.prior ? ` from ${k.prior}` : ''}` : ''}${k.period ? ` (${k.period})` : ''}.`,
    page: k.page,
  }));
  for (const f of flags || []) if (points.length < 5 && f?.signal) points.push({ text: `${f.signal}${/[.!?]$/.test(f.signal) ? '' : '.'}`, page: f.page ?? null });
  return points.slice(0, 5);
}

export const changeText = c => (c ? `${c.value >= 0 ? '▲' : '▼'} ${Math.abs(c.value).toFixed(1)}${c.unit === 'pts' ? ' pts' : '%'}` : '');

// Text read from some PDFs was stored double-encoded (UTF-8 bytes read as Latin-1: "â‚¹" for "₹"). Display repair only;
// the ingestion fix is Phase 2.1.
const MOJIBAKE = [['â‚¹', '₹'], ['â€”', '—'], ['â€“', '–'], ['â€™', '’'], ['â€˜', '‘'], ['â€œ', '“'], ['â€\u009d', '”'], ['â€¦', '…'], ['Â ', ' '], ['Â', '']];
export function cleanText(text) {
  let s = String(text ?? '');
  if (!/[âÂ]/.test(s)) return s;
  for (const [bad, good] of MOJIBAKE) s = s.split(bad).join(good);
  return s;
}
