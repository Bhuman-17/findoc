// Admin console v1 logic (MASTER RUN 4, 1.7). The SLO numbers come only from slo_report.json (via /api/admin/slo).
export const GROUP_ORDER = ['Correctness & quality', 'Retrieval', 'Performance', 'Accuracy', 'Safety'];
export const STATUS_LABEL = { met: 'Met', close: 'Close', missed: 'Missed', not_measured: 'Not measured' };

export function sloValue(row, value = row?.actual) {
  if (value == null || !row) return '—';
  if (row.kind === 'ratio') return `${(value * 100).toFixed(1).replace(/\.0$/, '')}%`;
  if (row.kind === 'seconds') return `${Number(value).toFixed(1)} s`;
  return String(value);
}

export function sloTarget(row) {
  if (!row) return '';
  const op = { '>=': '≥ ', '<=': '≤ ', '<': '< ', '==': '' }[row.operator] ?? '';
  const t = row.kind === 'ratio' ? `${Math.round(row.target * 100)}%` : row.kind === 'seconds' ? `${row.target} s` : String(row.target);
  return row.kind === 'ratio' && row.target === 1 && row.operator === '>=' ? '100%' : `${op}${t}`;
}

export function groupBars(run) {
  return GROUP_ORDER.map(g => {
    const rows = (run?.slos || []).filter(r => r.group === g).sort((a, b) => a.number - b.number);
    return { group: g, met: rows.filter(r => r.status === 'met').length, total: rows.length, cells: rows.map(r => r.status) };
  }).filter(g => g.total);
}

/** "All 4 safety targets are met. Retrieval quality and speed are the gaps." — from the run itself. */
export function headline(run) {
  if (!run) return 'No SLO run recorded yet.';
  const bars = groupBars(run);
  const safety = bars.find(b => b.group === 'Safety');
  const gaps = bars.filter(b => b.met < b.total).map(b => b.group.toLowerCase());
  const lead = safety ? (safety.met === safety.total ? `All ${safety.total} safety targets are met.` : `${safety.met} of ${safety.total} safety targets are met.`) : '';
  const tail = !gaps.length ? 'Every target is met.' : `${gaps.length === 1 ? gaps[0] : `${gaps.slice(0, -1).join(', ')} and ${gaps[gaps.length - 1]}`} ${gaps.length === 1 ? 'is' : 'are'} the gap${gaps.length === 1 ? '' : 's'}.`;
  return `${lead} ${tail.charAt(0).toUpperCase()}${tail.slice(1)}`.trim();
}

/** Rows = objectives, columns = runs oldest → latest (at most 5). */
export function matrix(runs) {
  const cols = [...(runs || [])].slice(0, 5).reverse();
  const first = cols[cols.length - 1];
  return { columns: cols.map(r => r.generated_at), rows: (first?.slos || []).map(row => ({
    key: row.key, number: row.number, label: row.label, target: sloTarget(row),
    cells: cols.map(r => (r.slos || []).find(x => x.key === row.key)?.status || 'not_measured'),
  })) };
}

export const filterSlos = (run, f) => (run?.slos || []).filter(r => f === 'all' || (f === 'missed' ? r.status !== 'met' : r.group.toLowerCase().startsWith(f)));

/** Cost: US dollars first; rupees only when a USD→INR rate is known (never a dash in place of a known USD value). */
export function money(usd, rate) {
  if (usd == null || !Number.isFinite(Number(usd))) return { primary: '—', secondary: null };
  const v = Number(usd);
  const primary = `$${v < 1 ? v.toFixed(4) : v.toLocaleString('en-US', { maximumFractionDigits: 2 })}`;
  const r = Number(rate);
  return { primary, secondary: Number.isFinite(r) && r > 0 ? `₹${(v * r).toLocaleString('en-IN', { maximumFractionDigits: 2 })}` : null };
}

/** Latency tiles = the three latency SLOs of the latest run (not the audit-table P95). */
export function latencyTiles(run) {
  const row = (run?.slos || []).find(r => r.key === 'latency');
  return (row?.parts || []).map(p => ({ label: p.label, value: p.actual == null ? '—' : `${Number(p.actual).toFixed(1)} s`, target: `≤ ${p.target} s`, status: p.status }));
}
