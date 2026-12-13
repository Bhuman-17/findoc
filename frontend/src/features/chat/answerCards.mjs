// Pure helpers for chat answer cards (built server-side from the answer's own sources).
const TYPES = new Set(['chart', 'exact', 'quote', 'comparison', 'fund', 'calc', 'news', 'portfolio', 'history', 'series', 'market', 'results']);

export function cardList(payload) {
  const cards = Array.isArray(payload?.cards) ? payload.cards : [];
  return cards.filter(c => c && TYPES.has(c.type)).slice(0, 4);
}

export function followupList(payload) {
  const items = Array.isArray(payload?.followups) ? payload.followups : [];
  return items.filter(t => typeof t === 'string' && t.trim().length > 2 && t.length <= 160).slice(0, 3);
}

export function formatPct(value) {
  const n = Number(value);
  if (!Number.isFinite(n)) return 'n/a';
  return `${n > 0 ? '+' : ''}${n.toFixed(2)}%`;
}

const ORDER = {'1m': 0, '3m': 1, '6m': 2, '1y': 3, '3y': 4, '5y': 5, '10y': 6};
export function fundBars(card) {
  return (Array.isArray(card?.returns) ? card.returns : [])
    .map(r => ({period: String(r.period || ''), value: Number(r.value_pct), method: r.method || ''}))
    .filter(r => r.period && Number.isFinite(r.value))
    .sort((a, b) => (ORDER[a.period] ?? 99) - (ORDER[b.period] ?? 99));
}

export function growthSeries(card) {
  return (Array.isArray(card?.series) ? card.series : [])
    .map(p => ({year: Number(p.year), invested: Number(p.invested), value: Number(p.value)}))
    .filter(p => Number.isFinite(p.year) && Number.isFinite(p.value) && Number.isFinite(p.invested));
}

// 5045760 -> "₹50.46L", 12000000 -> "₹1.20Cr" (chart axis labels only)
export function shortInr(value) {
  const n = Number(value);
  if (!Number.isFinite(n)) return '';
  const a = Math.abs(n);
  if (a >= 1e7) return `₹${(n / 1e7).toFixed(2)}Cr`;
  if (a >= 1e5) return `₹${(n / 1e5).toFixed(2)}L`;
  if (a >= 1e3) return `₹${(n / 1e3).toFixed(1)}K`;
  return `₹${Math.round(n)}`;
}

export function safeLink(url) {
  try {
    const u = new URL(String(url || ''));
    return u.protocol === 'https:' || u.protocol === 'http:' ? u.href : null;
  } catch { return null; }
}

// ---- Release 11: KPI tiles and price-history charts ---------------------------------------
export const RANGES = [{ id: '1W', days: 7 }, { id: '1M', days: 31 }, { id: '1Y', days: 366 }];

// "HDFCBANK.BSE" -> "HDFCBANK"; anything that is not a plain listing symbol -> null (no chart).
export function historySymbol(symbol) {
  const s = String(symbol || '').trim().toUpperCase().replace(/\.(BSE|NS|BO|NSE)$/, '');
  // Index and commodity symbols (^NSEI, GC=F, INR=X) chart through the same history endpoint.
  return /^\^?[A-Z0-9&_-]{1,24}(=[A-Z])?$/.test(s) ? s : null;
}

// The quote tile's price is the chart's last point (live 2026-11-13: tile ₹1,147.90, chart "Last" ₹1,151.20).
// Same day -> replace that close; a newer day -> append it; older or invalid -> unchanged.
export function withLivePoint(series, live) {
  const pts = Array.isArray(series) ? series : [];
  const price = Number(live?.price);
  const day = String(live?.as_of || '').slice(0, 10);
  if (!pts.length || !Number.isFinite(price) || price <= 0 || !/^\d{4}-\d{2}-\d{2}$/.test(day)) return pts;
  const last = pts[pts.length - 1];
  if (day === last.date) return [...pts.slice(0, -1), { ...last, close: price }];
  if (day > last.date) return [...pts, { date: day, close: price }];
  return pts;
}

export function sliceRange(series, days, today = null) {
  const pts = (Array.isArray(series) ? series : []).filter(p => p && p.date && Number.isFinite(Number(p.close)));
  if (!pts.length) return [];
  const end = new Date(`${today || pts[pts.length - 1].date}T00:00:00Z`);
  const start = new Date(end.getTime() - days * 86400000).toISOString().slice(0, 10);
  return pts.filter(p => p.date >= start);
}

// Joins several series on date. mode 'pct' rebases each line to % change from its first point in range.
export function chartRows(seriesList, mode = 'price') {
  const byDate = new Map();
  seriesList.forEach((series, i) => {
    const first = series.length ? Number(series[0].close) : null;
    for (const p of series) {
      const row = byDate.get(p.date) || { date: p.date };
      row[`p${i}`] = Number(p.close);
      if (mode === 'pct' && first) row[`s${i}`] = Math.round(((Number(p.close) - first) / first) * 10000) / 100;
      else row[`s${i}`] = Number(p.close);
      byDate.set(p.date, row);
    }
  });
  return [...byDate.values()].sort((a, b) => (a.date < b.date ? -1 : 1));
}

export function rangeChange(series) {
  if (!Array.isArray(series) || series.length < 2) return null;
  const a = Number(series[0].close), b = Number(series[series.length - 1].close);
  return a > 0 ? Math.round(((b - a) / a) * 10000) / 100 : null;
}

// "2026-11-11 15:58" -> "11 Nov 2026, 3:58 pm"; "2026-11-09" -> "9 Nov 2026"
const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
export function friendlyDate(value) {
  const m = String(value || '').match(/^(\d{4})-(\d{2})-(\d{2})(?:[ T](\d{2}):(\d{2}))?/);
  if (!m) return value ? String(value) : '';
  const day = `${Number(m[3])} ${MONTHS[Number(m[2]) - 1]} ${m[1]}`;
  if (!m[4]) return day;
  const h = Number(m[4]);
  return `${day}, ${h % 12 || 12}:${m[5]} ${h < 12 ? 'am' : 'pm'}`;
}

export function shortDate(value) {
  const m = String(value || '').match(/^\d{4}-(\d{2})-(\d{2})/);
  return m ? `${Number(m[2])} ${MONTHS[Number(m[1]) - 1]}` : '';
}

export function gapTile(gap) {
  if (!gap || !Number.isFinite(Number(gap.ratio))) return null;
  const unit = gap.unit === 'INR' ? '₹' : '';
  const diff = Number(gap.difference);
  return {
    value: `${Number(gap.ratio).toFixed(2)}×`,
    detail: `${unit}${Math.abs(diff).toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })} higher · ${formatPct(gap.pct)}`,
    caption: `${gap.higher} vs ${gap.lower}`,
  };
}

// EMI: interest vs principal in years 1, 5, 10, 15 and the last year (design v2 p8), from the calculator's schedule.
export function emiBars(card) {
  const rows = (Array.isArray(card?.yearly) ? card.yearly : []).filter(y => Number.isFinite(Number(y.year)));
  if (rows.length < 2) return [];
  const last = rows[rows.length - 1].year;
  const pick = new Set([1, 5, 10, 15, 20, 25, 30].filter(y => y < last).concat(last));
  return rows.filter(y => pick.has(Number(y.year))).slice(-6).map(y => ({ year: `Y${y.year}`, interest: Number(y.interest), principal: Number(y.principal) }));
}

// Quote tiles (design p3): day range and 52-week range from the chart provider, only when present.
export function rangeTiles(ranges, unit = 'INR') {
  const sign = unit === 'INR' ? '₹' : '';
  const fmt = v => `${sign}${Number(v).toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
  const out = [];
  for (const [key, label] of [['day', 'Day range'], ['week52', '52-week range']]) {
    const r = ranges?.[key];
    if (r && Number.isFinite(Number(r.low)) && Number.isFinite(Number(r.high)) && Number(r.low) > 0 && Number(r.low) <= Number(r.high)) {
      out.push({ label, value: `${fmt(r.low)} – ${fmt(r.high)}` });
    }
  }
  return out;
}


// Chart tooltips (v1.4.1 crash fix): Recharts passes the series NAME (e.g. "Tata Motors PV") as the formatter's second
// argument, not the dataKey ("s0"); the old code read items[Number(name.slice(1))] → undefined → `.unit` threw on
// hover and the uncaught error blanked the app. Find the series by entry.dataKey, then by key, then by name; never throw.
export function seriesIndex(key, entry, list = [], nameOf = s => s?.label ?? s?.name) {
  for (const k of [entry?.dataKey, key]) {
    const m = /^s(\d+)$/.exec(String(k ?? ''));
    if (m && Number(m[1]) < list.length) return Number(m[1]);
  }
  const byName = list.findIndex(s => s && key != null && nameOf(s) === key);
  return byName;   // -1 when unknown
}

export function seriesTooltip(value, key, entry, { items = [], compare = false } = {}) {
  try {
    const i = seriesIndex(key, entry, items);
    const it = i >= 0 ? items[i] : null;
    const label = it?.label ?? it?.name ?? (key != null ? String(key) : '');
    const plain = v => { const n = Number(v); return Number.isFinite(n) ? n.toLocaleString('en-IN', { maximumFractionDigits: 2 }) : ''; };
    if (compare) {
      const price = i >= 0 ? entry?.payload?.[`p${i}`] : undefined;
      const priceText = it?.unit ? unitValue(price, it.unit) : plain(price);
      return [priceText ? `${formatPct(value)} · ${priceText}` : formatPct(value), label];
    }
    return [it?.unit ? unitValue(value, it.unit) : plain(value), label];
  } catch {
    return [String(value ?? ''), key != null ? String(key) : ''];
  }
}

// Price-history answers (chat memory step 1): value formatting by unit, the date/close/% change
// table, and the CSV the user downloads. Values are the server's validated closes, unchanged.
export function unitValue(value, unit) {
  const n = Number(value);
  if (!Number.isFinite(n)) return '';
  const two = n.toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  if (unit === 'INR' || unit === 'INR per USD') return `₹${two}`;
  if (unit === 'points') return two;
  if (String(unit || '').startsWith('USD')) return `$${n.toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
  return two;
}

export function unitLabel(unit) {
  return { INR: '₹', points: 'points', 'INR per USD': '₹ per USD' }[unit] || unit || '';
}

export function seriesTable(points) {
  const pts = (Array.isArray(points) ? points : []).filter(p => p && p.date && Number.isFinite(Number(p.close)));
  return pts.map((p, i) => {
    const prev = i ? Number(pts[i - 1].close) : null;
    const change = prev ? Math.round(((Number(p.close) - prev) / prev) * 10000) / 100 : null;
    return { date: p.date, close: Number(p.close), change };
  });
}

export function seriesCsv(card) {
  const items = Array.isArray(card?.items) ? card.items : [];
  const esc = v => (/[",\n]/.test(String(v)) ? `"${String(v).replace(/"/g, '""')}"` : String(v));
  const lines = ['instrument,symbol,unit,date,close,change_pct'];
  for (const it of items) {
    for (const r of seriesTable(it.points)) {
      lines.push([it.label, it.symbol, it.unit, r.date, r.close.toFixed(2), r.change == null ? '' : r.change.toFixed(2)].map(esc).join(','));
    }
  }
  return lines.join('\n') + '\n';
}

export function seriesFileName(card) {
  const name = (card?.items || []).map(i => String(i.label || i.symbol || '')).join('-vs-') || 'prices';
  return `${name.replace(/[^A-Za-z0-9]+/g, '-').replace(/^-|-$/g, '').toLowerCase()}-${card?.period?.id || 'history'}.csv`;
}
