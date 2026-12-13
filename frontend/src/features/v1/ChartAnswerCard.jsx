// Chart answer card (V1Ask): takeaway, chart, page chips, chart-type switch, Show data, Add to report dashboard,
// Download PNG. Drawn only from a chart spec the backend returned (chartSpec.mjs); missing values are listed, never filled.
import { useMemo, useRef, useState } from 'react';
import { Bar, CartesianGrid, Cell, ComposedChart, Legend, Line, Pie, PieChart, ResponsiveContainer, Scatter, ScatterChart, Tooltip, XAxis, YAxis } from 'recharts';
import { allowedTypes, chartTypeLabel, dataTable, sourceChips, validChart, waterfallRows } from './chartSpec.mjs';
import { chartMotion } from './v1Data.mjs';
import { PageChip, useReducedMotion } from './V1Parts.jsx';

const COLORS = ['var(--pg-c1)', 'var(--pg-c2)', 'var(--pg-c3)', 'var(--pg-c4)', 'var(--pg-c5)', 'var(--pg-c6)'];
const fmt = v => (v == null ? '—' : Number(v).toLocaleString('en-IN', { maximumFractionDigits: 2 }));

async function downloadPng(node, name) {
  const svg = node?.querySelector('svg.recharts-surface');
  if (!svg) return;
  const clone = svg.cloneNode(true);
  const box = svg.getBoundingClientRect();
  const css = getComputedStyle(node);
  clone.setAttribute('xmlns', 'http://www.w3.org/2000/svg');
  clone.setAttribute('width', box.width); clone.setAttribute('height', box.height);
  // CSS variables do not survive serialisation: resolve the series colours used by the chart.
  clone.querySelectorAll('[fill^="var("],[stroke^="var("]').forEach(el => {
    for (const attr of ['fill', 'stroke']) {
      const v = el.getAttribute(attr);
      if (v?.startsWith('var(')) el.setAttribute(attr, css.getPropertyValue(v.slice(4, -1).trim()).trim() || '#4C8DFF');
    }
  });
  const img = new Image();
  const url = URL.createObjectURL(new Blob([new XMLSerializer().serializeToString(clone)], { type: 'image/svg+xml' }));
  await new Promise((res, rej) => { img.onload = res; img.onerror = rej; img.src = url; });
  const canvas = document.createElement('canvas');
  const scale = 2;
  canvas.width = box.width * scale; canvas.height = box.height * scale;
  const ctx = canvas.getContext('2d');
  ctx.fillStyle = css.getPropertyValue('--a-panel').trim() || '#0C172A';
  ctx.fillRect(0, 0, canvas.width, canvas.height);
  ctx.scale(scale, scale); ctx.drawImage(img, 0, 0);
  URL.revokeObjectURL(url);
  const a = document.createElement('a');
  a.href = canvas.toDataURL('image/png');
  a.download = `${String(name || 'FinDoc chart').replace(/[^\w\- ]+/g, '').slice(0, 60)}.png`;
  a.click();
}

export default function ChartAnswerCard({ card, streaming = false, onPin, onOpenPage }) {
  const types = useMemo(() => allowedTypes(card), [card]);
  const [type, setType] = useState(types[0]);
  const [showData, setShowData] = useState(false);
  const [pinState, setPinState] = useState('');
  const box = useRef(null);
  const reduced = useReducedMotion();
  if (!validChart(card)) return null;
  const xKey = card.x.key;
  const motion = chartMotion({ reduced, streaming, points: card.rows.length * card.series.length });
  const table = dataTable(card);
  const chips = sourceChips(card);
  const right = card.series.some(s => s.axis === 'right');

  const chart = () => {
    if (type === 'pie') {
      const s = card.series[0];
      return <PieChart><Tooltip formatter={v => fmt(v)}/>
        <Pie data={card.rows.filter(r => r[s.key] != null)} dataKey={s.key} nameKey={xKey} innerRadius="45%" outerRadius="80%" {...motion}>
          {card.rows.map((_, i) => <Cell key={i} fill={COLORS[i % COLORS.length]}/>)}
        </Pie><Legend/></PieChart>;
    }
    if (type === 'scatter') {
      const [a, b] = card.series;
      return <ScatterChart margin={{ top: 10, right: 16, bottom: 4, left: 0 }}>
        <CartesianGrid stroke="var(--a-grid, var(--a-line))" strokeDasharray="3 3"/>
        <XAxis dataKey={a.key} name={a.name} tick={{ fill: 'var(--a-muted)', fontSize: 12 }}/>
        <YAxis dataKey={b.key} name={b.name} tick={{ fill: 'var(--a-muted)', fontSize: 12 }}/>
        <Tooltip formatter={v => fmt(v)}/><Scatter data={card.rows} fill={COLORS[0]} {...motion}/></ScatterChart>;
    }
    const rows = type === 'waterfall' ? waterfallRows(card) : card.rows;
    return <ComposedChart data={rows} margin={{ top: 18, right: right ? 8 : 16, bottom: 4, left: 0 }}>
      <CartesianGrid stroke="var(--a-grid, var(--a-line))" strokeDasharray="3 3" vertical={false}/>
      <XAxis dataKey={xKey} tick={{ fill: 'var(--a-muted)', fontSize: 12 }}/>
      <YAxis yAxisId="left" tick={{ fill: 'var(--a-muted)', fontSize: 12 }} width={56}/>
      {type === 'combo' && right && <YAxis yAxisId="right" orientation="right" tick={{ fill: 'var(--a-muted)', fontSize: 12 }} width={44}/>}
      <Tooltip formatter={v => fmt(v)} contentStyle={{ background: 'var(--a-panel)', border: '1px solid var(--a-line)', color: 'var(--a-text)' }}/>
      <Legend/>
      {type === 'waterfall' ? <>
        <Bar dataKey="base" stackId="w" fill="transparent" legendType="none" yAxisId="left" isAnimationActive={false}/>
        <Bar dataKey="delta" stackId="w" name={card.series[0].name} yAxisId="left" {...motion}>
          {rows.map((r, i) => <Cell key={i} fill={r.up === false ? 'var(--pg-neg)' : COLORS[0]}/>)}
        </Bar>
      </> : card.series.map((s, i) => {
        const axis = type === 'combo' && s.axis === 'right' ? 'right' : 'left';
        const asLine = type === 'line' || (type === 'combo' && s.kind === 'line');
        return asLine
          ? <Line key={s.key} dataKey={s.key} name={`${s.name}${s.unit ? ` (${s.unit})` : ''}`} yAxisId={axis} stroke={COLORS[(i + 1) % COLORS.length]} strokeWidth={2.5} dot connectNulls={false} {...motion}/>
          : <Bar key={s.key} dataKey={s.key} name={`${s.name}${s.unit ? ` (${s.unit})` : ''}`} yAxisId={axis} fill={COLORS[i % COLORS.length]} radius={[4, 4, 0, 0]} stackId={type === 'stacked' ? 's' : undefined} {...motion}/>;
      })}
    </ComposedChart>;
  };

  return (
    <article className="v1-card v1-chart-card" aria-label={card.title}>
      {card.takeaway && <p className="v1-takeaway"><strong>In short:</strong> {card.takeaway}</p>}
      <div className="v1-chart-box">
        <h3>{card.title}</h3>
        <div ref={box} className="v1-chart-area"><ResponsiveContainer width="100%" height={280}>{chart()}</ResponsiveContainer></div>
        {chips.length > 0 && <div className="v1-row v1-chart-sources"><span>Numbers from:</span>
          {chips.map(c => <PageChip key={`${c.page}-${c.image}`} page={c.page} image={c.image} table={c.table} onOpen={onOpenPage}/>)}</div>}
        {types.length > 1 && <div className="v1-row" role="group" aria-label="Chart type"><span className="v1-muted">Chart type:</span>
          {types.map(t => <button key={t} type="button" className="v1-chip" aria-pressed={t === type} onClick={() => setType(t)}>{chartTypeLabel(t)}</button>)}</div>}
        <div className="v1-row">
          <button type="button" className="v1-btn v1-btn-sm" aria-expanded={showData} onClick={() => setShowData(v => !v)}>{showData ? 'Hide data' : 'Show data'}</button>
          {onPin && <button type="button" className="v1-btn v1-btn-sm" disabled={pinState === 'saving' || pinState === 'saved'}
            onClick={async () => { setPinState('saving'); try { await onPin(card); setPinState('saved'); } catch { setPinState('error'); } }}>
            {pinState === 'saved' ? 'Added to report dashboard' : pinState === 'error' ? 'Could not add · retry' : 'Add to report dashboard'}</button>}
          <button type="button" className="v1-btn v1-btn-sm" onClick={() => downloadPng(box.current, card.title)}>Download PNG</button>
        </div>
      </div>
      {showData && <div className="v1-chart-data">
        <table><thead><tr>{table.columns.map(c => <th key={c} scope="col">{c}</th>)}</tr></thead>
          <tbody>{table.rows.map((r, i) => <tr key={i}>{r.map((v, j) => <td key={j}>{typeof v === 'number' ? fmt(v) : v ?? '—'}</td>)}</tr>)}</tbody></table>
      </div>}
      {(card.missing || []).length > 0 && <p className="v1-note">Missing: {card.missing.join('; ')}.</p>}
      <p className="v1-note">Only numbers found in the sources are plotted. If a value is missing, the chart says so instead of guessing.</p>
    </article>
  );
}
