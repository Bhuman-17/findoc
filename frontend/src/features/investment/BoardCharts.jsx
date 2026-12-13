import { useState } from 'react';
import { Bar, BarChart, CartesianGrid, Cell, LabelList, Legend, Line, LineChart, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import { PRICE_RANGES, changePct, otherCharts, priceCharts, sliceDays, statementCharts, tailRiskChart, volatilityChart } from './boardChartData.mjs';

// Theme tokens (light and dark) from answer-r11.css; fallbacks are the dark values.
const C1 = 'var(--a-s1, #4C7DFF)', C2 = 'var(--a-s2, #F2A65A)', POS = 'var(--a-pos, #2E9E6A)', NEG = 'var(--a-neg, #D64545)';
const AXIS = { fill: 'var(--a-faint, #7D8BA1)', fontSize: 11 };
const GRID = 'var(--a-grid, rgba(120,150,190,.18))';
const TIP = { background: 'var(--a-panel, #0F192B)', color: 'var(--a-text, #E6ECF4)', border: '1px solid var(--a-line-2, #2A3A55)', borderRadius: 10, fontSize: 12 };
const n = v => Number(v).toLocaleString('en-IN', { maximumFractionDigits: 1 });
const pct = v => (v == null ? '' : `${v > 0 ? '+' : ''}${Number(v).toFixed(1)}%`);

function Frame({ chart, children, tools }) {
  return <figure className="board-chart">
    <div className="board-chart-head"><figcaption>{chart.title}</figcaption>{tools}</div>
    {chart.takeaway && <p className="board-chart-takeaway">{chart.takeaway}</p>}
    {children}
    <footer className="board-chart-foot">Source: {chart.source}{chart.asOf ? ` · data as of ${chart.asOf}` : ''}</footer>
  </figure>;
}

function PeriodBars({ chart }) {
  const [a, b] = [chart.periods[0], chart.periods[chart.periods.length - 1]];
  return <Frame chart={chart}>
    <ResponsiveContainer width="100%" height={230}>
      <BarChart data={chart.rows} margin={{ top: 22, right: 8, bottom: 0, left: 8 }}>
        <CartesianGrid strokeDasharray="3 3" vertical={false} stroke={GRID}/>
        <XAxis dataKey="company" tick={AXIS} axisLine={false} tickLine={false}/>
        <YAxis tick={AXIS} axisLine={false} tickLine={false} width={64} domain={[0, 'auto']} tickFormatter={n}/>
        <Tooltip contentStyle={TIP} formatter={(v, k) => [n(v), k]}/>
        <Legend wrapperStyle={{ fontSize: 12 }}/>
        <Bar dataKey={a} name={a} fill={C2} radius={[3, 3, 0, 0]} isAnimationActive={false}/>
        <Bar dataKey={b} name={b} fill={C1} radius={[3, 3, 0, 0]} isAnimationActive={false}>
          <LabelList dataKey="change" position="top" formatter={pct} style={{ fontSize: 11, fill: 'var(--a-text, #E6ECF4)' }}/>
        </Bar>
      </BarChart>
    </ResponsiveContainer>
  </Frame>;
}

function TailRisk({ chart }) {
  return <Frame chart={chart}>
    <ResponsiveContainer width="100%" height={Math.max(170, chart.rows.length * 56)}>
      <BarChart data={chart.rows} layout="vertical" margin={{ top: 4, right: 40, bottom: 0, left: 8 }}>
        <CartesianGrid strokeDasharray="3 3" horizontal={false} stroke={GRID}/>
        <XAxis type="number" tick={AXIS} axisLine={false} tickLine={false} domain={[Math.floor(chart.min), 0]} tickFormatter={v => `${v}%`}/>
        <YAxis type="category" dataKey="company" tick={AXIS} axisLine={false} tickLine={false} width={96}/>
        <ReferenceLine x={0} stroke="var(--a-faint, #7D8BA1)"/>
        <Tooltip contentStyle={TIP} formatter={(v, k) => [`${Number(v).toFixed(1)}%`, k]}/>
        <Legend wrapperStyle={{ fontSize: 12 }}/>
        <Bar dataKey="var95" name="Typical bad week (VaR 95%)" fill="rgba(214,69,69,.45)" isAnimationActive={false}>
          <LabelList dataKey="var95" position="left" formatter={v => `${Number(v).toFixed(1)}%`} style={{ fontSize: 10 }}/></Bar>
        <Bar dataKey="es95" name="Average of worst 5% of weeks" fill="rgba(214,69,69,.7)" isAnimationActive={false}>
          <LabelList dataKey="es95" position="left" formatter={v => `${Number(v).toFixed(1)}%`} style={{ fontSize: 10 }}/></Bar>
        <Bar dataKey="worst" name="Worst week" fill={NEG} isAnimationActive={false}>
          <LabelList dataKey="worst" position="left" formatter={v => `${Number(v).toFixed(1)}%`} style={{ fontSize: 10 }}/></Bar>
      </BarChart>
    </ResponsiveContainer>
  </Frame>;
}

function Price({ chart }) {
  const available = PRICE_RANGES.filter((r, i) => i === 0 || sliceDays(chart.points, r.days).length < chart.points.length || r.id === '5Y');
  const [range, setRange] = useState('1Y');
  const days = PRICE_RANGES.find(r => r.id === range)?.days || 366;
  const pts = sliceDays(chart.points, days);
  const change = pts.length > 1 ? changePct(pts[0].value, pts[pts.length - 1].value) : null;
  const colour = change != null && change < 0 ? NEG : POS;
  const withTakeaway = { ...chart, takeaway: change != null ? `${pct(change)} over ${range} (${pts[0].date} → ${pts[pts.length - 1].date}).` : '' };
  return <Frame chart={withTakeaway} tools={<div className="range-switch" role="group" aria-label="Price range">
    {available.map(r => <button key={r.id} className={r.id === range ? 'active' : ''} aria-pressed={r.id === range} onClick={() => setRange(r.id)}>{r.id}</button>)}</div>}>
    <ResponsiveContainer width="100%" height={210}>
      <LineChart data={pts} margin={{ top: 8, right: 10, bottom: 0, left: 8 }}>
        <CartesianGrid strokeDasharray="3 3" vertical={false} stroke={GRID}/>
        <XAxis dataKey="date" tick={AXIS} axisLine={false} tickLine={false} minTickGap={36} tickFormatter={d => String(d).slice(0, 7)}/>
        <YAxis tick={AXIS} axisLine={false} tickLine={false} width={64} domain={['auto', 'auto']} tickFormatter={v => `₹${n(v)}`}/>
        <Tooltip contentStyle={TIP} formatter={v => [`₹${n(v)}`, 'Weekly close']}/>
        <Line type="monotone" dataKey="value" stroke={colour} strokeWidth={2.2} dot={false} isAnimationActive={false}/>
      </LineChart>
    </ResponsiveContainer>
  </Frame>;
}

function Volatility({ chart }) {
  return <Frame chart={chart}>
    <ResponsiveContainer width="100%" height={Math.max(150, chart.rows.length * 44)}>
      <BarChart data={chart.rows} layout="vertical" margin={{ top: 4, right: 48, bottom: 0, left: 8 }}>
        <CartesianGrid strokeDasharray="3 3" horizontal={false} stroke={GRID}/>
        <XAxis type="number" tick={AXIS} axisLine={false} tickLine={false} domain={[0, 'auto']} tickFormatter={v => `${v}%`}/>
        <YAxis type="category" dataKey="company" tick={AXIS} axisLine={false} tickLine={false} width={96}/>
        <ReferenceLine x={chart.average} stroke={C2} strokeDasharray="4 3" label={{ value: `average ${chart.average.toFixed(1)}%`, fill: C2, fontSize: 11, position: 'top' }}/>
        <Tooltip contentStyle={TIP} formatter={v => [`${Number(v).toFixed(1)}% a year`, 'Volatility']}/>
        <Bar dataKey="value" radius={[0, 3, 3, 0]} isAnimationActive={false}>
          {chart.rows.map(r => <Cell key={r.company} fill={r.value >= chart.average ? NEG : C1}/>)}
          <LabelList dataKey="value" position="right" formatter={v => `${Number(v).toFixed(1)}%`} style={{ fontSize: 11 }}/>
        </Bar>
      </BarChart>
    </ResponsiveContainer>
  </Frame>;
}

export default function BoardCharts({ charts, renderLegacy }) {
  const periods = statementCharts(charts), tail = tailRiskChart(charts), prices = priceCharts(charts), vol = volatilityChart(charts);
  const rest = otherCharts(charts);
  if (!periods.length && !tail && !prices.length && !vol && !rest.length) return null;
  return <div className="board-charts">
    {periods.map(c => <PeriodBars key={c.title} chart={c}/>)}
    {tail && <TailRisk chart={tail}/>}
    {vol && <Volatility chart={vol}/>}
    {prices.map(c => <Price key={c.title} chart={c}/>)}
    {rest.length > 0 && renderLegacy?.(rest)}
  </div>;
}
