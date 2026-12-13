// Investment Board charts, new style (Step 3). Pure helpers over report.charts from the backend; values
// are never changed, only regrouped: statements as period bars with % change, one combined tail-risk
// chart sorted by risk, price lines with 1Y/3Y/5Y + change, volatility with labels. Every chart gets a
// title with units, its source, data date and a one-line takeaway built from the same numbers.

const pct = v => `${v > 0 ? '+' : ''}${Number(v).toFixed(1)}%`;
const short = name => String(name || '').replace(/\s+(?:Limited|Ltd\.?|Company Limited|Corporation)$/i, '').replace(/\s+Company$/i, '');
const unitLabel = u => (u === 'INR crore' ? '₹ crore' : u === 'INR' ? '₹' : u || '');
const sourceOf = c => [...new Set((c.evidence || []).map(e => e.source).filter(Boolean))].slice(0, 2).join(', ');
const dateOf = c => (c.evidence || []).map(e => e.as_of).filter(Boolean).sort().pop() || '';

export function changePct(a, b) {
  const x = Number(a), y = Number(b);
  return Number.isFinite(x) && Number.isFinite(y) && x !== 0 ? ((y - x) / Math.abs(x)) * 100 : null;
}

// "Suzlon Energy Limited - Revenue from Operations" (2 periods) -> one grouped bar chart per measure.
export function statementCharts(charts) {
  const groups = new Map();
  for (const c of charts || []) {
    if (c.kind !== 'line' || !Array.isArray(c.data) || c.data.length < 2 || c.data.length > 6) continue;
    if (!/ - /.test(c.title || '') || !/crore|million|billion|INR crore|USD|EUR/i.test(c.unit || '') ) continue;
    const [entity, measure] = c.title.split(' - ');
    const key = `${measure}|${c.unit}`;
    if (!groups.has(key)) groups.set(key, { measure, unit: c.unit, rows: [], periods: new Set(), sources: new Set(), dates: [] });
    const g = groups.get(key);
    const row = { company: short(entity) };
    c.data.forEach(p => { row[p.label] = Number(p.value); g.periods.add(p.label); });
    const first = c.data[0], last = c.data[c.data.length - 1];
    row.change = changePct(first.value, last.value);
    g.rows.push(row);
    const s = sourceOf(c); if (s) g.sources.add(s);
    const d = dateOf(c); if (d) g.dates.push(d);
  }
  return [...groups.values()].map(g => {
    const periods = [...g.periods].sort();
    const ranked = g.rows.filter(r => r.change != null).sort((a, b) => b.change - a.change);
    const takeaway = ranked.length > 1
      ? `${ranked[0].company} changed most (${pct(ranked[0].change)}); ${ranked[ranked.length - 1].company} least (${pct(ranked[ranked.length - 1].change)}).`
      : ranked.length ? `${ranked[0].company}: ${pct(ranked[0].change)} from ${periods[0]} to ${periods[periods.length - 1]}.` : '';
    return { type: 'periods', title: `${g.measure} (${unitLabel(g.unit)}) · ${periods[0]} vs ${periods[periods.length - 1]}`,
      periods, rows: g.rows, source: [...g.sources].join('; ') || 'Company annual reports', asOf: g.dates.sort().pop() || '', takeaway };
  });
}

// "<SYM> - historical weekly tail returns" bars (one chart each) -> one chart, sorted from highest risk.
export function tailRiskChart(charts) {
  const rows = [];
  let source = '', asOf = '';
  for (const c of charts || []) {
    if (c.kind !== 'bar' || !/tail returns/i.test(c.title || '')) continue;
    const name = (c.evidence?.[0]?.entity) || c.title.split(' - ')[0];
    const get = re => { const p = (c.data || []).find(x => re.test(x.label)); return p ? Number(p.value) : null; };
    rows.push({ company: short(name), var95: get(/VaR/i), es95: get(/shortfall/i), worst: get(/worst/i) });
    source = source || sourceOf(c); asOf = [asOf, dateOf(c)].sort().pop();
  }
  if (!rows.length) return null;
  rows.sort((a, b) => (a.es95 ?? 0) - (b.es95 ?? 0));            // most negative (riskiest) first
  const top = rows[0];
  return { type: 'tail', title: 'Weekly downside risk (% weekly return) · sorted from highest risk', rows,
    min: Math.min(0, ...rows.flatMap(r => [r.var95, r.es95, r.worst]).filter(Number.isFinite)),
    source: source || 'Market data provider', asOf,
    takeaway: `${top.company} has the deepest losses: worst week ${top.worst?.toFixed(1)}%, average of the worst 5% of weeks ${top.es95?.toFixed(1)}%.` };
}

export const PRICE_RANGES = [{ id: '1Y', days: 366 }, { id: '3Y', days: 1096 }, { id: '5Y', days: 1827 }];

export function priceCharts(charts) {
  return (charts || []).filter(c => c.kind === 'line' && /price/i.test(c.title || '') && (c.data || []).length > 4).map(c => ({
    type: 'price', title: `${c.title.replace(/\s*-\s*adjusted weekly price/i, '')} · weekly closing price (${unitLabel(c.unit)})`,
    points: c.data.map(p => ({ date: p.label, value: Number(p.value) })).filter(p => Number.isFinite(p.value)),
    unit: c.unit, source: sourceOf(c) || 'Market data provider', asOf: dateOf(c) || c.data[c.data.length - 1].label }));
}

export function sliceDays(points, days) {
  if (!points?.length) return [];
  const end = new Date(`${points[points.length - 1].date}T00:00:00Z`).getTime();
  const start = new Date(end - days * 86400000).toISOString().slice(0, 10);
  return points.filter(p => p.date >= start);
}

export function volatilityChart(charts) {
  const c = (charts || []).find(x => x.kind === 'bar' && /volatility/i.test(x.title || ''));
  if (!c) return null;
  const rows = (c.data || []).map(p => ({ company: p.label, value: Number(p.value) })).filter(r => Number.isFinite(r.value))
    .sort((a, b) => b.value - a.value);
  if (!rows.length) return null;
  const avg = rows.reduce((s, r) => s + r.value, 0) / rows.length;
  return { type: 'volatility', title: 'Historical annualised price volatility (%) · higher = bigger price swings', rows, average: avg,
    source: sourceOf(c) || 'Market data provider', asOf: dateOf(c),
    takeaway: rows.length > 1 ? `${rows[0].company} swings most (${rows[0].value.toFixed(1)}% a year), about ${(rows[0].value / rows[rows.length - 1].value).toFixed(1)}× ${rows[rows.length - 1].company}.`
      : `${rows[0].company}: ${rows[0].value.toFixed(1)}% a year.` };
}

// Anything the new views do not cover is passed through unchanged.
export function otherCharts(charts) {
  return (charts || []).filter(c => !(c.kind === 'line' && / - /.test(c.title || '') && (c.data || []).length >= 2 && (c.data || []).length <= 6 && /crore|million|billion|USD|EUR/i.test(c.unit || ''))
    && !/tail returns/i.test(c.title || '') && !(c.kind === 'line' && /price/i.test(c.title || '') && (c.data || []).length > 4)
    && !(c.kind === 'bar' && /volatility/i.test(c.title || '')));
}
