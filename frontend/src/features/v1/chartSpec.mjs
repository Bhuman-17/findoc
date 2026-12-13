// Chart answer card contract (MASTER RUN 4: built in 1.2, produced by the chart builder skill in 3.1).
//   { type: 'chart', chart_type: 'combo'|'bar'|'line'|'pie'|'stacked'|'waterfall'|'scatter', title, takeaway,
//     x: { key, label }, series: [{ key, name, unit, kind: 'bar'|'line', axis: 'left'|'right' }],
//     rows: [{ [x.key]: label, [series.key]: number|null, _src: { [series.key]: { page, image, table, provider, as_of } } }],
//     sources: [{ page, image, table, label }], missing: [string] }
// Nothing here creates a number: missing values stay null and are listed, never filled in.

export const CHART_TYPES = ['combo', 'bar', 'line', 'waterfall', 'pie', 'stacked', 'scatter'];
const LABEL = { combo: 'Combo', bar: 'Bar', line: 'Line', waterfall: 'Waterfall', pie: 'Pie', stacked: 'Stacked', scatter: 'Scatter' };
export const chartTypeLabel = t => LABEL[t] || t;

const num = v => (typeof v === 'number' && Number.isFinite(v) ? v : null);

/** A spec the card can draw: an x key, at least one series and one row with at least one real value. */
export function validChart(spec) {
  if (!spec || spec.type !== 'chart' || !spec.x?.key || !Array.isArray(spec.series) || !spec.series.length || !Array.isArray(spec.rows)) return false;
  return spec.rows.some(r => spec.series.some(s => num(r?.[s.key]) != null));
}

/** Chart types this data supports (the switch only offers these). */
export function allowedTypes(spec) {
  if (!validChart(spec)) return [];
  const series = spec.series;
  const units = new Set(series.map(s => s.unit || ''));
  const out = [];
  if (series.length >= 2 && units.size >= 2) out.push('combo');        // e.g. revenue (₹ cr, bars) + growth (%, line)
  out.push('bar', 'line');
  if (series.length >= 2 && units.size === 1) out.push('stacked');
  const first = series[0].key;
  const vals = spec.rows.map(r => num(r[first])).filter(v => v != null);
  if (vals.length >= 2) out.push('waterfall');
  if (vals.length >= 2 && vals.length <= 8 && vals.every(v => v > 0) && units.size === 1 && series.length === 1) out.push('pie');
  if (series.length >= 2 && spec.rows.length >= 3) out.push('scatter');
  const preferred = CHART_TYPES.includes(spec.chart_type) && out.includes(spec.chart_type) ? spec.chart_type : out[0];
  return [preferred, ...out.filter(t => t !== preferred)];
}

/** Waterfall steps from the first series: each bar starts where the previous ended (values as reported). */
export function waterfallRows(spec) {
  const key = spec.series[0].key;
  let run = 0;
  return spec.rows.map((r, i) => {
    const v = num(r[key]);
    if (v == null) return { [spec.x.key]: r[spec.x.key], base: run, delta: null };
    const delta = i === 0 ? v : v - (num(spec.rows[i - 1]?.[key]) ?? v);
    const base = i === 0 ? 0 : Math.min(run, run + delta);
    run = i === 0 ? v : run + delta;
    return { [spec.x.key]: r[spec.x.key], base, delta: Math.abs(delta), up: delta >= 0 };
  });
}

/** "Data behind this chart": one row per x value, each series value with its source chip (page or provider). */
export function dataTable(spec) {
  if (!validChart(spec)) return { columns: [], rows: [] };
  const columns = [spec.x.label || 'Item', ...spec.series.map(s => `${s.name}${s.unit ? ` (${s.unit})` : ''}`), 'Source'];
  const rows = spec.rows.map(r => {
    const src = r._src || {};
    const pages = [...new Set(spec.series.map(s => src[s.key]).filter(Boolean)
      .map(x => (x.page != null ? `p. ${x.page}${x.image ? ' (image)' : ''}` : x.provider ? `${x.provider}${x.as_of ? ` · ${x.as_of}` : ''}` : '')).filter(Boolean))];
    return [r[spec.x.key], ...spec.series.map(s => num(r[s.key])), pages.join(', ')];
  });
  return { columns, rows };
}

/** Page chips under the chart ("Numbers from: p. 4 table · p. 7 chart (read from image)"). */
export function sourceChips(spec) {
  const seen = new Map();
  for (const s of spec?.sources || []) {
    if (s?.page == null) continue;
    const k = `${s.page}|${s.image ? 1 : 0}`;
    if (!seen.has(k)) seen.set(k, { page: s.page, image: !!s.image, table: !!s.table, label: s.label });
  }
  return [...seen.values()].sort((a, b) => Number(a.page) - Number(b.page));
}
