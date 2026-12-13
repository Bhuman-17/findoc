// Report dashboard visuals, built ONLY from the metrics the backend extracted (GET /api/documents/{id}/metrics).
// Reported values keep their page; ratios are labelled "calculated from p.X"; a prior-year value appears only when the
// report states a growth %, and is labelled "derived". Nothing is filled in when a figure is missing.

const CR = 1e7; // 1 crore
const HEADLINE = [['Total Revenue', 'Revenue'], ['EBITDA', 'EBITDA'], ['Net Income', 'Net profit']];
const GROWTH_FOR = { 'Total Revenue': ['Revenue Growth'], EBITDA: ['EBITDA Growth'], 'Net Income': ['Net Income Growth', 'Net Profit Growth'] };

const companyLevel = m => !m.segment || /company|consolidated|group/i.test(String(m.segment)) || m.scope === 'consolidated' && !m.segment;
const isMoney = m => /^(INR|USD|EUR|GBP)$/i.test(String(m.unit || ''));
const num = v => (typeof v === 'number' && Number.isFinite(v) ? v : (v != null && v !== '' && Number.isFinite(Number(v)) ? Number(v) : null));
const round = (v, d = 1) => Math.round(v * 10 ** d) / 10 ** d;

function pick(metrics, name, { period } = {}) {
  const rows = metrics.filter(m => m.metric === name && companyLevel(m) && num(m.value) != null && !m.derived);
  return rows.find(m => !period || m.period === period) || null;
}

/** Headline bars (₹ crore) with the stated YoY growth and, only when stated, the derived prior-year value. */
export function headline(metrics = []) {
  const revenue = pick(metrics, 'Total Revenue');
  const period = revenue?.period;
  const out = [];
  for (const [name, label] of HEADLINE) {
    const m = pick(metrics, name, { period });
    if (!m || !isMoney(m)) continue;
    const growth = (GROWTH_FOR[name] || []).map(g => pick(metrics, g, { period })).find(Boolean);
    const value = num(m.value) / CR;
    const g = growth ? num(growth.value) : null;
    out.push({ name: label, value: round(value), page: m.page ?? null, period: m.period || '', unit: m.unit,
      growth: g, growthPage: growth?.page ?? null,
      prior: g != null && g > -100 ? round(value / (1 + g / 100)) : null });
  }
  return out;
}

/** Ratios computed from two reported values of the same period; each names its pages. */
export function ratios(metrics = []) {
  const rev = pick(metrics, 'Total Revenue');
  if (!rev || !num(rev.value)) return [];
  const out = [];
  for (const [name, label] of [['EBITDA', 'EBITDA margin'], ['Net Income', 'Net margin']]) {
    const m = pick(metrics, name, { period: rev.period });
    if (!m || m.unit !== rev.unit) continue;
    const pages = [...new Set([m.page, rev.page].filter(p => p != null))];
    out.push({ name: label, value: round(num(m.value) / num(rev.value) * 100), unit: '%',
      note: `calculated from ${pages.length ? 'p.' + pages.join(', p.') : 'reported figures'}`, formula: `${label.split(' ')[0] === 'Net' ? 'Net profit' : 'EBITDA'} ÷ Revenue` });
  }
  return out;
}

/** Non-rupee figures stated in the report: company-level %, volume growth and counts (stores, launches). */
export function otherFigures(metrics = []) {
  return metrics.filter(m => num(m.value) != null && !m.derived && !isMoney(m) && m.page != null
      && (m.unit === 'count' || /volume/i.test(m.metric) || (m.unit === '%' && companyLevel(m) && !/^Revenue Growth$/.test(m.metric))))
    .map(m => ({ name: m.segment && !companyLevel(m) ? `${m.metric} · ${m.segment}` : m.metric, value: num(m.value), unit: m.unit, page: m.page,
      display: m.unit === '%' ? `${num(m.value)}%` : num(m.value).toLocaleString('en-IN') }));
}

/** Segment revenue growth (%) across all pages, highest first. */
export function segmentGrowth(metrics = []) {
  const seen = new Set();
  return metrics.filter(m => m.metric === 'Revenue Growth' && m.segment && !companyLevel(m) && num(m.value) != null && m.unit === '%')
    .filter(m => (seen.has(m.segment) ? false : seen.add(m.segment)))
    .map(m => ({ name: String(m.segment), value: num(m.value), page: m.page ?? null }))
    .sort((a, b) => b.value - a.value);
}

const key = c => String(c || '').toLowerCase().replace(/&/g, ' and ').replace(/\b(ltd|limited|plc|inc|the)\b|[^a-z0-9 ]/g, ' ').replace(/\s+/g, ' ').trim();

/** Same-company reports in date order -> one point per report for each headline metric, linked to report + page. */
export function trendAcrossReports(reports = []) {
  const groups = {};
  for (const r of reports) if (r?.company && key(r.company)) (groups[key(r.company)] ||= []).push(r);
  const series = Object.values(groups).find(g => g.length >= 2);
  if (!series) return null;
  const points = series.map(r => {
    const row = { report: r.label, documentId: r.documentId, period: '' };
    for (const [name, label] of HEADLINE) {
      const m = pick(r.metrics || [], name);
      if (m && isMoney(m)) { row[label] = round(num(m.value) / CR); row[`${label} page`] = m.page ?? null; row.period = row.period || m.period || ''; }
    }
    row.sortKey = periodSortKey(row.period);
    return row;
  }).filter(p => HEADLINE.some(([, l]) => p[l] != null));
  if (points.length < 2) return null;
  points.sort((a, b) => String(a.sortKey || a.period).localeCompare(String(b.sortKey || b.period)));
  const metricsShown = HEADLINE.map(([, l]) => l).filter(l => points.filter(p => p[l] != null).length >= 2);
  return metricsShown.length ? { points, metrics: metricsShown } : null;
}

/** Order reports chronologically using their period text ("quarter ended 30 June 2026"). */
export function periodSortKey(period = '') {
  const months = { january: 1, february: 2, march: 3, april: 4, may: 5, june: 6, july: 7, august: 8, september: 9, october: 10, november: 11, december: 12 };
  const m = String(period).toLowerCase().match(/(january|february|march|april|may|june|july|august|september|october|november|december)\s+(\d{4})/);
  return m ? `${m[2]}-${String(months[m[1]]).padStart(2, '0')}` : String(period);
}

export function enough(rows, min = 2) { return Array.isArray(rows) && rows.length >= min; }

const HEAD_NAMES = new Set(['Total Revenue', 'EBITDA', 'Net Income', 'Revenue Growth']);

/** Company-level rupee figures beyond the headline (net debt, capex, cash…) in ₹ crore, each with its page. */
export function otherMoney(metrics = []) {
  const seen = new Set();
  return metrics.filter(m => isMoney(m) && companyLevel(m) && !m.derived && !HEAD_NAMES.has(m.metric) && num(m.value) != null && m.page != null)
    .filter(m => (seen.has(m.metric) ? false : seen.add(m.metric)))
    .map(m => ({ name: m.metric, value: round(num(m.value) / CR), page: m.page, display: `₹${round(num(m.value) / CR).toLocaleString('en-IN')} cr` }));
}

/** One card per business segment with its reported rupee figures (revenue, EBITDA…), each with its page. */
export function segmentCards(metrics = []) {
  const cards = new Map();
  for (const m of metrics) {
    if (!m.segment || companyLevel(m) || m.derived || num(m.value) == null) continue;
    if (!isMoney(m) && m.unit !== '%') continue;
    const card = cards.get(m.segment) || { segment: String(m.segment), items: [] };
    if (!card.items.some(i => i.name === m.metric)) {
      card.items.push({ name: m.metric, page: m.page ?? null,
        display: isMoney(m) ? `₹${round(num(m.value) / CR).toLocaleString('en-IN')} cr` : `${num(m.value)}%` });
    }
    cards.set(m.segment, card);
  }
  return [...cards.values()].filter(c => c.items.some(i => i.display.startsWith('₹')));
}
