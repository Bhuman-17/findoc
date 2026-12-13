import { useEffect, useMemo, useState } from 'react';
import { Area, AreaChart, Bar, BarChart, CartesianGrid, Cell, Line, LineChart, Pie, PieChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import { Calculator, Landmark, Layers3, Newspaper, Sparkles } from 'lucide-react';
import { cardList, followupList, formatPct, fundBars, growthSeries, shortInr, safeLink,
  RANGES, historySymbol, sliceRange, withLivePoint, chartRows, rangeChange, friendlyDate, shortDate, gapTile, emiBars, rangeTiles,
  unitValue, unitLabel, seriesTable, seriesCsv, seriesFileName, seriesIndex, seriesTooltip } from './answerCards.mjs';
import ChartBoundary from './ChartBoundary.jsx';
import { getPriceHistory } from '../../services/api.js';
import ChartAnswerCard from '../v1/ChartAnswerCard.jsx';
import ExactTableCard from '../v1/ExactTableCard.jsx';
import { pinChart } from '../../services/api.js';
import { chartMotion } from '../v1/v1Data.mjs';
// Shared motion rules for answer charts (MASTER RUN 4, 1.8): no entrance above 200 points or for reduced motion.
const motion = points => chartMotion({ reduced: typeof window !== 'undefined' && !!window.matchMedia?.('(prefers-reduced-motion: reduce)').matches, points });

const tip = {background:'var(--a-panel, #0F192B)',color:'var(--a-text, #E6ECF4)',border:'1px solid var(--a-line-2, #2A3A55)',borderRadius:10,fontSize:12,boxShadow:'0 8px 24px rgba(0,0,0,.18)'};
const Ref = ({ id }) => id ? <span className="answer-card-ref" title="Source">{id}</span> : null;
const money = (display, unit) => unit === 'INR' ? `₹${display}` : `${display}${unit ? ` ${unit}` : ''}`;

// Series colours come from the theme (answer-r11.css) so both light and dark stay readable.
const SERIES = ['var(--a-s1, #4C7DFF)', 'var(--a-s2, #F2A65A)', 'var(--a-s3, #7FD1B9)', 'var(--a-s4, #C59BFF)'];
const AXIS = { fill: 'var(--a-faint, #7D8BA1)', fontSize: 11 };
const GRID = 'var(--a-grid, rgba(120,150,190,.18))';

// One cached request per listing; the range buttons only re-slice it.
const historyCache = new Map();
function useHistory(symbols) {
  const key = symbols.join('|');
  const [state, setState] = useState({ loading: !!symbols.length, series: [], failed: false });
  useEffect(() => {
    if (!symbols.length) return undefined;
    let live = true;
    Promise.all(symbols.map(sym => {
      if (!historyCache.has(sym)) historyCache.set(sym, getPriceHistory(sym).catch(() => ({ available: false })));
      return historyCache.get(sym);
    })).then(results => {
      if (!live) return;
      const ok = results.every(r => r && r.available && Array.isArray(r.series) && r.series.length > 1);
      setState({ loading: false, series: ok ? results.map(r => r.series) : [], failed: !ok,
        meta: ok ? results.map(r => ({ entity: r.entity, source: r.source, interval: r.interval, ranges: r.ranges || {} })) : [],
        reason: ok ? '' : (results.find(r => r && !r.available)?.reason || '') });
    });
    return () => { live = false; };
  }, [key]); // eslint-disable-line react-hooks/exhaustive-deps
  return state;
}

function PriceHistory({ items, live }) {
  const symbols = useMemo(() => items.map(i => historySymbol(i.symbol)).filter(Boolean), [items]);
  const usable = symbols.length === items.length && symbols.length > 0;
  const { loading, series: fetched, failed, meta = [] } = useHistory(usable ? symbols : []);
  const series = live && fetched.length === 1 ? [withLivePoint(fetched[0], live)] : fetched;
  const [range, setRange] = useState('1M');
  if (!usable) return null;
  if (failed) return <div className="answer-chart answer-chart-empty" role="note">
    Price history isn't available for {items.map(i => i.name).join(' and ')} right now, so no chart is shown.</div>;
  const named = items.map((it, i) => ({ ...it, name: it.name === it.symbol && meta[i]?.entity ? meta[i].entity : it.name }));
  const days = RANGES.find(r => r.id === range)?.days || 31;
  const sliced = series.map(s => sliceRange(s, days));
  const compare = named.length > 1;
  const rows = chartRows(sliced, compare ? 'pct' : 'price');
  const label = { '1W': 'week', '1M': 'month', '1Y': 'year' }[range];
  // One stock reads like a market app: green when the range is up, red when down, with high/low.
  const single = !compare && sliced[0]?.length ? sliced[0] : null;
  const singleChange = single ? rangeChange(single) : null;
  const colour = i => (single ? (singleChange < 0 ? 'var(--a-neg, #FF8A8A)' : 'var(--a-pos, #7FD1B9)') : SERIES[i % SERIES.length]);
  const closes = single ? single.map(p => Number(p.close)) : [];
  // Indices are points, not rupees (M05: "Where is the Nifty 50 today?").
  const rupees = !items.some(i => i.unit && i.unit !== 'INR');
  const inr = v => `${rupees ? '₹' : ''}${Number(v).toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
  return <figure className="answer-chart">
    <div className="answer-chart-head">
      <figcaption>{compare ? `Change over the last ${label}` : `Price over the last ${label}`}</figcaption>
      <div className="range-switch" role="group" aria-label="Chart range">
        {RANGES.map(r => <button key={r.id} className={r.id === range ? 'active' : ''} aria-pressed={r.id === range} onClick={() => setRange(r.id)}>{r.id}</button>)}
      </div>
    </div>
    {loading ? <div className="answer-chart-loading" role="status">Loading price history…</div> : <>
      <ChartBoundary height={210}><ResponsiveContainer width="100%" height={210}>
        <LineChart data={rows} margin={{ top: 8, right: 10, bottom: 0, left: compare ? -6 : 6 }}>
          <CartesianGrid strokeDasharray="3 3" vertical={false} stroke={GRID}/>
          <XAxis dataKey="date" tick={AXIS} tickFormatter={shortDate} minTickGap={28} axisLine={false} tickLine={false}/>
          <YAxis tick={AXIS} axisLine={false} tickLine={false} width={compare ? 52 : 64} domain={['auto', 'auto']}
            tickFormatter={v => compare ? `${v > 0 ? '+' : ''}${v}%` : `${rupees ? '₹' : ''}${Number(v).toLocaleString('en-IN')}`}/>
          <Tooltip contentStyle={tip} labelFormatter={friendlyDate}
            formatter={(v, key, entry) => { try { const i = seriesIndex(key, entry, named, s => s?.name); const price = i >= 0 ? entry?.payload?.[`p${i}`] : undefined;
              return [compare ? `${formatPct(v)}${price != null ? ` · ${inr(price)}` : ''}` : inr(v), i >= 0 ? named[i]?.name : String(key ?? '')]; } catch { return [String(v ?? ''), String(key ?? '')]; } }}/>
          {named.map((it, i) => <Line {...motion(rows.length * named.length)} key={it.name || i} type="monotone" dataKey={`s${i}`} name={it.name} stroke={colour(i)} strokeWidth={2.4} dot={false} connectNulls/>)}
        </LineChart>
      </ResponsiveContainer></ChartBoundary>
      <div className="answer-chart-legend">{named.map((it, i) => { const ch = rangeChange(sliced[i]);
        return <span key={it.name || i}><i style={{ background: colour(i) }}/>{it.name}{ch != null && <b className={ch < 0 ? 'neg' : 'pos'}>{formatPct(ch)}</b>}</span>; })}
        {single && closes.length > 1 && <span className="chart-range-stats">High {inr(Math.max(...closes))} · Low {inr(Math.min(...closes))} · Last {inr(closes[closes.length - 1])}</span>}</div>
      <div className="answer-card-foot">{historyFoot(meta)}</div>
    </>}
  </figure>;
}

function historyFoot(meta) {
  const sources = [...new Set(meta.map(m => m?.source).filter(Boolean))].join(', ') || 'Public price history';
  const weekly = meta.some(m => m?.interval === 'weekly');
  return `${weekly ? 'Weekly' : 'Daily'} closing prices · ${sources} · not a live quote`;
}

function HistoryCard({ card }) {
  const items = (card.items || []).slice(0, 3);
  return <div className="answer-card history-card r11"><PriceHistory items={items}/></div>;
}

function PriceTile({ row, index }) {
  return <div className="kpi-tile">
    <div className="kpi-label"><i style={{ background: SERIES[index % SERIES.length] }}/>{row.name}{row.exchange ? ` · ${row.exchange}` : ''}<Ref id={row.citation_id}/></div>
    <div className="kpi-value">{money(row.display, row.unit)}</div>
    <div className="kpi-foot">{row.as_of ? `as of ${friendlyDate(row.as_of)}` : 'date not given'}</div>
  </div>;
}

function QuoteCard({ card }) {
  const items = [{ name: card.name, symbol: card.symbol, unit: card.unit }];
  // Day and 52-week ranges come from the same (cached) history request as the chart.
  const sym = historySymbol(card.symbol);
  const { meta = [] } = useHistory(sym ? [sym] : []);
  const tiles = rangeTiles(meta[0]?.ranges, card.unit || 'INR');
  return <div className="answer-card quote-card r11">
    <div className={`kpi-grid ${tiles.length ? 'with-ranges' : 'one'}`}><PriceTile row={card} index={0}/>
      {tiles.map(t => <div className="kpi-tile range-tile" key={t.label}><span>{t.label}</span><strong>{t.value}</strong></div>)}</div>
    <PriceHistory items={items} live={{ price: card.price, as_of: card.as_of }}/>
  </div>;
}

// Two companies' latest annual figures side by side (fundamentals comparison lane).
function FundamentalsCard({ card }) {
  const [a, b] = card.names || ['A', 'B'];
  const show = (v, unit) => (v == null ? '—' : unit === '%' ? `${Number(v).toFixed(1)}%` : `${Number(v).toFixed(2)}x`);
  return <div className="answer-card comparison-card fundamentals r11">
    {card.title && <div className="answer-card-title">{card.title}</div>}
    <table className="fundamentals-table"><thead><tr><th scope="col">Measure</th><th scope="col">{a}</th><th scope="col">{b}</th></tr></thead>
      <tbody>{(card.metrics || []).map(m => <tr key={m.label}><th scope="row">{m.label}<small>{m.higher_is_better ? 'higher is better' : 'lower is better'}</small></th>
        <td className={m.better === 'a' ? 'better' : ''}>{show(m.a, m.unit)}{m.better === 'a' && <span aria-label="better"> ✓</span>}</td>
        <td className={m.better === 'b' ? 'better' : ''}>{show(m.b, m.unit)}{m.better === 'b' && <span aria-label="better"> ✓</span>}</td></tr>)}</tbody></table>
    {card.note && <p className="answer-card-note">{card.note}</p>}
  </div>;
}

function ComparisonCard({ card }) {
  if (card.variant === 'fundamentals') return <FundamentalsCard card={card}/>;
  const rows = card.rows || [];
  const gap = gapTile(card.gap);
  const items = rows.map(r => ({ name: r.name, symbol: r.symbol }));
  return <div className="answer-card comparison-card r11">
    <div className={`kpi-grid${gap ? '' : ' no-gap'}`}>
      {rows.slice(0, gap ? 2 : 4).map((r, i) => <PriceTile key={r.citation_id || i} row={r} index={i}/>)}
      {gap && <div className="kpi-tile gap">
        <div className="kpi-label">Gap<Ref id={card.gap.citation_id}/></div>
        <div className="kpi-value">{gap.value}</div>
        <div className="kpi-foot">{gap.detail}</div>
      </div>}
    </div>
    <PriceHistory items={items}/>
    {card.note && <p className="answer-card-note">{card.note}</p>}
    {card.gap?.formula && <details className="calc-details">
      <summary>How we calculated this</summary>
      <div>{card.gap.formula} · Calculated by FinDoc's calculator, not by the AI.</div>
    </details>}
  </div>;
}

function FundCard({ card }) {
  const bars = fundBars(card);
  return <div className="answer-card fund-card">
    <div className="answer-card-head"><Landmark size={15}/><strong>{card.name}</strong><Ref id={card.citation_id}/></div>
    <div className="answer-card-stats"><div><span>NAV</span><strong>₹{card.nav}</strong><small>{card.nav_date}</small></div>
      {bars.map(b => <div key={b.period}><span>{b.period} {b.method === 'CAGR' ? 'CAGR' : 'return'}</span><strong className={b.value < 0 ? 'neg' : 'pos'}>{formatPct(b.value)}</strong></div>)}</div>
    {bars.length > 1 && <ResponsiveContainer width="100%" height={130}>
      <BarChart data={bars} margin={{top:6,right:8,bottom:0,left:-18}}>
        <CartesianGrid strokeDasharray="3 3" vertical={false} stroke="rgba(120,150,190,.18)"/>
        <XAxis dataKey="period" tick={{fill:'#7f9bbd',fontSize:11}}/><YAxis tick={{fill:'#7f9bbd',fontSize:11}} unit="%"/>
        <Tooltip contentStyle={tip} formatter={v => formatPct(v)}/>
        <Bar dataKey="value" radius={[5,5,0,0]}>{bars.map(b => <Cell key={b.period} fill={b.value < 0 ? '#ff7a7a' : '#5b8cff'}/>)}</Bar>
      </BarChart></ResponsiveContainer>}
    <div className="answer-card-foot">Point-to-point from AMFI NAV history · past performance, excludes loads and taxes</div>
  </div>;
}

// EMI (design v2 p8): where the money goes (loan vs interest) and interest vs principal by year.
function EmiCharts({ card }) {
  const split = card.split;
  const total = split.reduce((a, s) => a + Number(s.value || 0), 0) || 1;
  const loanShare = Math.round((Number(split[0].value) / total) * 100);
  const bars = emiBars(card);
  return <div className="emi-charts">
    <figure className="emi-donut"><figcaption>Where your money goes</figcaption>
      <div className="emi-donut-body">
        <ResponsiveContainer width={150} height={150}><PieChart><Pie data={split} dataKey="value" nameKey="name" innerRadius={46} outerRadius={70} startAngle={90} endAngle={-270} stroke="none" isAnimationActive={false}>
          <Cell fill={SERIES[0]}/><Cell fill={SERIES[1]}/></Pie></PieChart></ResponsiveContainer>
        <strong className="emi-donut-center">{loanShare}%</strong>
      </div>
      <div className="answer-chart-legend"><span><i style={{ background: SERIES[0] }}/>Loan {loanShare}%</span><span><i style={{ background: SERIES[1] }}/>Interest {100 - loanShare}%</span></div>
    </figure>
    {bars.length > 1 && <figure className="emi-bars"><figcaption>Interest vs principal in each year (₹ lakh)</figcaption>
      <ResponsiveContainer width="100%" height={180}><BarChart data={bars} margin={{ top: 16, right: 6, bottom: 0, left: 0 }} barGap={4}>
        <CartesianGrid strokeDasharray="3 3" vertical={false} stroke={GRID}/>
        <XAxis dataKey="year" tick={AXIS} axisLine={false} tickLine={false}/>
        <YAxis tick={AXIS} axisLine={false} tickLine={false} width={44} tickFormatter={v => `${(v / 100000).toFixed(1)}L`}/>
        <Tooltip contentStyle={tip} formatter={(v, n) => [shortInr(v), n === 'interest' ? 'Interest' : 'Principal']}/>
        <Bar dataKey="interest" fill={SERIES[1]} radius={[4, 4, 0, 0]} isAnimationActive={false}/>
        <Bar dataKey="principal" fill={SERIES[0]} radius={[4, 4, 0, 0]} isAnimationActive={false}/>
      </BarChart></ResponsiveContainer>
      <div className="answer-chart-legend"><span><i style={{ background: SERIES[1] }}/>Interest</span><span><i style={{ background: SERIES[0] }}/>Principal</span></div>
    </figure>}
  </div>;
}

function CalcCard({ card }) {
  const series = growthSeries(card);
  return <div className="answer-card calc-card">
    <div className="answer-card-head"><Calculator size={15}/><strong>{card.title}</strong><Ref id={card.citation_id}/></div>
    <div className="calc-headline">{card.headline}</div>
    <div className="answer-card-stats">{(card.rows || []).map(([label, value]) => <div key={label}><span>{label}</span><strong>{value}</strong></div>)}</div>
    {series.length > 1 && <ResponsiveContainer width="100%" height={150}>
      <AreaChart data={series} margin={{top:6,right:8,bottom:0,left:4}}>
        <CartesianGrid strokeDasharray="3 3" vertical={false} stroke="rgba(120,150,190,.18)"/>
        <XAxis dataKey="year" tick={{fill:'#7f9bbd',fontSize:11}} tickFormatter={y => `Y${y}`}/>
        <YAxis tick={{fill:'#7f9bbd',fontSize:11}} tickFormatter={shortInr} width={58}/>
        <Tooltip contentStyle={tip} formatter={(v, n) => [shortInr(v), n === 'value' ? 'Value' : 'Invested']} labelFormatter={y => `Year ${y}`}/>
        <Area type="monotone" dataKey="invested" stroke="#7f9bbd" fill="rgba(127,155,189,.18)"/>
        <Area type="monotone" dataKey="value" stroke="#5b8cff" fill="rgba(91,140,255,.28)"/>
      </AreaChart></ResponsiveContainer>}
    {(card.split || []).length === 2 && <EmiCharts card={card}/>}
    {(card.notes || []).length > 0 && <ul className="calc-notes">{card.notes.map(n => <li key={n}>{n}</li>)}</ul>}
    <div className="answer-card-foot">{card.formula}{['emi', 'capital_gains', 'fd', 'rd', 'ppf'].includes(card.kind) ? '' : ' · assumed returns, not guaranteed'}</div>
  </div>;
}

function NewsCard({ card }) {
  // News-only answers: a dated timeline (design p9). Mixed answers keep the compact source list.
  if (card.title !== 'Sources') return <div className="answer-card news-timeline">
    <div className="answer-card-head"><Newspaper size={15}/><strong>Timeline</strong></div>
    <ol>{(card.items || []).map(item => { const href = safeLink(item.url); return <li key={item.citation_id}>
      <time>{item.date ? friendlyDate(item.date) : ''}</time>
      <div><p>{href ? <a href={href} target="_blank" rel="noopener noreferrer">{item.title}</a> : <span>{item.title}</span>}<Ref id={item.citation_id}/></p>
        {item.publisher && <small>{item.publisher}</small>}</div></li>; })}</ol>
  </div>;
  return <div className="answer-card news-card">
    <div className="answer-card-head"><Newspaper size={15}/><strong>{card.title || 'Latest coverage'}</strong></div>
    <ul>{(card.items || []).map(item => { const href = safeLink(item.url); return <li key={item.citation_id}>
      <Ref id={item.citation_id}/>{href ? <a href={href} target="_blank" rel="noopener noreferrer">{item.title}</a> : <span>{item.title}</span>}
      <small>{[item.publisher, item.date].filter(Boolean).join(' · ')}</small></li>; })}</ul>
  </div>;
}

function PortfolioCard({ card }) {
  return <div className="answer-card portfolio-card">
    <div className="answer-card-head"><Layers3 size={15}/><strong>{card.name}</strong><Ref id={card.citation_id}/></div>
    <div className="answer-card-stats">
      <div><span>Risk</span><strong>{card.risk_category || 'Not rated'}</strong></div>
      <div><span>Breaches</span><strong className={card.breaches ? 'neg' : 'pos'}>{card.breaches}</strong></div>
      <div><span>Human review</span><strong className={card.needs_human_review ? 'neg' : 'pos'}>{card.needs_human_review ? 'Required' : 'No'}</strong></div>
    </div>
    <ul className="portfolio-bars">{(card.checks || []).slice(0, 6).map(c => <li key={c.asset}>
      <span>{c.asset}</span><i aria-hidden="true"><b style={{ width: `${Math.min(100, (c.allocation_pct / Math.max(c.limit_pct * 2, c.allocation_pct)) * 100)}%` }} className={c.breached ? 'over' : ''}/><u style={{ left: `${Math.min(100, (c.limit_pct / Math.max(c.limit_pct * 2, c.allocation_pct)) * 100)}%` }}/></i>
      <em>{c.allocation_pct}% / {c.limit_pct}%</em></li>)}</ul>
    {(card.gaps || []).length > 0 && <div className="answer-card-foot">{card.gaps[0]}</div>}
  </div>;
}

// Price-history answer: the validated closes the server sent (no extra request), as a chart, a
// date / close / % change table and a CSV download. Indices are in points, never rupees.
function SeriesCard({ card }) {
  const items = (card.items || []).filter(i => Array.isArray(i.points) && i.points.length > 1).slice(0, 3);
  const [showAll, setShowAll] = useState(false);
  if (!items.length) return null;
  const compare = items.length > 1;
  const rows = chartRows(items.map(i => i.points), compare ? 'pct' : 'price');
  const one = compare ? null : items[0];
  const change = one ? rangeChange(one.points) : null;
  const colour = i => (one ? (change < 0 ? 'var(--a-neg, #FF8A8A)' : 'var(--a-pos, #7FD1B9)') : SERIES[i % SERIES.length]);
  const table = one ? seriesTable(one.points).reverse() : [];
  const shown = showAll ? table : table.slice(0, 10);
  const download = () => {
    const blob = new Blob([seriesCsv(card)], { type: 'text/csv;charset=utf-8' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url; a.download = seriesFileName(card); document.body.appendChild(a); a.click(); a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  };
  const unitNote = one ? unitLabel(one.unit) : '% change from the first day';
  return <div className="answer-card series-card r11">
    <figure className="answer-chart">
      <div className="answer-chart-head">
        <figcaption>{card.title}{card.period?.id ? ` · ${card.period.id}` : ''}<span className="series-unit">{unitNote}</span></figcaption>
        <button type="button" className="series-download" onClick={download}>Download CSV</button>
      </div>
      <ChartBoundary height={220}><ResponsiveContainer width="100%" height={220}>
        <LineChart data={rows} margin={{ top: 8, right: 10, bottom: 0, left: 6 }}>
          <CartesianGrid strokeDasharray="3 3" vertical={false} stroke={GRID}/>
          <XAxis dataKey="date" tick={AXIS} tickFormatter={shortDate} minTickGap={28} axisLine={false} tickLine={false}/>
          <YAxis tick={AXIS} axisLine={false} tickLine={false} width={70} domain={['auto', 'auto']}
            tickFormatter={v => compare ? `${v > 0 ? '+' : ''}${v}%` : unitValue(v, one?.unit).replace(/\.00$/, '')}/>
          <Tooltip contentStyle={tip} labelFormatter={friendlyDate}
            formatter={(v, key, entry) => seriesTooltip(v, key, entry, { items, compare })}/>
          {items.map((it, i) => <Line {...motion(rows.length * items.length)} key={it.symbol} type="monotone" dataKey={`s${i}`} name={it.label} stroke={colour(i)} strokeWidth={2.4} dot={false} connectNulls/>)}
        </LineChart>
      </ResponsiveContainer></ChartBoundary>
      <div className="answer-chart-legend">{items.map((it, i) => { const ch = rangeChange(it.points);
        return <span key={it.symbol}><i style={{ background: colour(i) }}/>{it.label}{ch != null && <b className={ch < 0 ? 'neg' : 'pos'}>{formatPct(ch)}</b>}<Ref id={it.citation_id}/></span>; })}</div>
    </figure>
    {one && <div className="series-table-wrap">
      <table className="series-table">
        <caption className="sr-only">{one.label} daily closes</caption>
        <thead><tr><th scope="col">Date</th><th scope="col">Close{one.unit === 'points' ? ' (points)' : ''}</th><th scope="col">% change</th></tr></thead>
        <tbody>{shown.map(r => <tr key={r.date}><td>{friendlyDate(r.date)}</td><td>{unitValue(r.close, one.unit)}</td>
          <td className={r.change == null ? '' : r.change < 0 ? 'neg' : 'pos'}>{r.change == null ? '—' : formatPct(r.change)}</td></tr>)}</tbody>
      </table>
      {table.length > 10 && <button type="button" className="series-more" onClick={() => setShowAll(v => !v)}>
        {showAll ? 'Show the latest 10' : `Show all ${table.length} days`}</button>}
    </div>}
    <div className="answer-card-foot">{[...new Set(items.map(i => i.source).filter(Boolean))].join(', ') || 'Public price history'} · daily closing values · not a live quote</div>
  </div>;
}

// "How is the market today?": index tiles with intraday lines, sector bars (from 0, green/red), movers.
function MarketCard({ card }) {
  const sectors = (card.sectors || []).filter(s => Number.isFinite(Number(s.change_pct)));
  const pct = v => `${v > 0 ? '+' : ''}${Number(v).toFixed(2)}%`;
  return <div className="answer-card market-card r11">
    <div className="market-status"><span className={card.market_open ? 'open' : 'closed'}>{card.market_open ? 'Market open' : 'Market closed'}</span>
      {card.as_of && <span className="market-asof">as of {friendlyDate(String(card.as_of).replace('T', ' '))} IST</span>}<Ref id={card.citation_id}/></div>
    <div className="market-tiles">{(card.indices || []).map(i => <div className="kpi-tile" key={i.label}>
      <div className="kpi-label">{i.label}</div>
      <div className="kpi-value">{Number(i.price).toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}</div>
      <div className={`kpi-foot ${i.change_pct < 0 ? 'neg' : 'pos'}`}>{pct(i.change_pct)}</div>
      {Array.isArray(i.intraday) && i.intraday.length > 1 && <ResponsiveContainer width="100%" height={36}>
        <LineChart data={i.intraday} margin={{ top: 2, right: 0, bottom: 0, left: 0 }}>
          <YAxis hide domain={['auto', 'auto']}/>
          <Line {...motion((i.intraday || []).length)} type="monotone" dataKey="value" dot={false} strokeWidth={1.6} stroke={i.change_pct < 0 ? 'var(--a-neg, #FF8A8A)' : 'var(--a-pos, #7FD1B9)'}/>
        </LineChart></ResponsiveContainer>}
    </div>)}</div>
    {sectors.length > 1 && <figure className="answer-chart">
      <figcaption>Sector indices · day change (%)</figcaption>
      <ResponsiveContainer width="100%" height={Math.max(120, sectors.length * 28)}>
        <BarChart data={sectors} layout="vertical" margin={{ top: 4, right: 44, bottom: 0, left: 8 }}>
          <XAxis type="number" tick={AXIS} axisLine={false} tickLine={false} tickFormatter={v => `${v}%`} domain={[dataMin => Math.min(0, dataMin), dataMax => Math.max(0, dataMax)]}/>
          <YAxis type="category" dataKey="label" tick={AXIS} axisLine={false} tickLine={false} width={64}/>
          <Tooltip contentStyle={tip} formatter={v => [pct(v), 'Day change']}/>
          <Bar dataKey="change_pct" radius={[3, 3, 3, 3]} label={{ position: 'right', fill: 'var(--a-faint, #7D8BA1)', fontSize: 11, formatter: pct }}>
            {sectors.map(s => <Cell key={s.label} fill={s.change_pct < 0 ? 'var(--a-neg, #FF8A8A)' : 'var(--a-pos, #7FD1B9)'}/>)}
          </Bar>
        </BarChart>
      </ResponsiveContainer>
    </figure>}
    {((card.gainers || []).length > 0 || (card.losers || []).length > 0) && <div className="market-movers">
      {[['Top gainers', card.gainers || []], ['Top losers', card.losers || []]].map(([title, rows]) => rows.length > 0 && <div key={title}>
        <h4>{title}</h4>
        <ul>{rows.map(m => <li key={m.symbol}><span>{m.name}</span><b className={m.change_pct < 0 ? 'neg' : 'pos'}>{pct(m.change_pct)}</b></li>)}</ul>
      </div>)}
    </div>}
    <div className="answer-card-foot">{card.source || 'Public market data'} · among the large companies FinDoc tracks</div>
  </div>;
}

// Company results from the user's own filing: revenue and profit by quarter (bars from 0), pages cited.
function ResultsCard({ card }) {
  const rows = (card.quarters || []).map(q => ({ period: q.period, revenue: q.revenue_cr, profit: q.net_profit_cr }));
  const crore = v => (Number.isFinite(Number(v)) ? `₹${Number(v).toLocaleString('en-IN', { maximumFractionDigits: 0 })} cr` : '—');
  const chart = (key, title, colour) => rows.some(r => Number.isFinite(Number(r[key]))) && <figure className="answer-chart results-chart" key={key}>
    <figcaption>{title} (₹ crore)</figcaption>
    <ResponsiveContainer width="100%" height={170}>
      <BarChart data={rows} margin={{ top: 18, right: 8, bottom: 0, left: 8 }}>
        <CartesianGrid strokeDasharray="3 3" vertical={false} stroke={GRID}/>
        <XAxis dataKey="period" tick={AXIS} axisLine={false} tickLine={false}/>
        <YAxis tick={AXIS} axisLine={false} tickLine={false} width={64} domain={[0, 'auto']} tickFormatter={v => Number(v).toLocaleString('en-IN')}/>
        <Tooltip contentStyle={tip} formatter={v => [crore(v), title]}/>
        <Bar dataKey={key} fill={colour} radius={[4, 4, 0, 0]} label={{ position: 'top', fill: 'var(--a-faint, #7D8BA1)', fontSize: 11, formatter: v => Number(v).toLocaleString('en-IN', { maximumFractionDigits: 0 }) }}/>
      </BarChart>
    </ResponsiveContainer>
  </figure>;
  return <div className="answer-card results-card r11">
    <div className="answer-card-head"><Landmark size={15}/><strong>{card.company} · quarterly results</strong>{(card.citation_ids || []).slice(0, 3).map(id => <Ref key={id} id={id}/>)}</div>
    <div className="results-charts">{chart('revenue', 'Revenue', SERIES[0])}{chart('profit', 'Net profit', SERIES[2])}</div>
    <div className="answer-card-foot">As reported in your filing · consolidated · {card.unit}</div>
  </div>;
}

const RENDER = { chart: ChartAnswerCard, exact: ExactTableCard, market: MarketCard, results: ResultsCard, series: SeriesCard, history: HistoryCard, quote: QuoteCard, comparison: ComparisonCard, fund: FundCard, calc: CalcCard, news: NewsCard, portfolio: PortfolioCard };

export function AnswerCards({ payload }) {
  const cards = cardList(payload);
  if (!cards.length) return null;
  // 3.1: a chart drawn from one of the user's reports can be pinned to that report's dashboard.
  return <div className="answer-cards">{cards.map((card, i) => { const C = RENDER[card.type];
    const onPin = card.type === 'chart' && card.document_id ? c => pinChart(c.document_id, c) : undefined;
    return <C key={`${card.type}-${i}`} card={card} onPin={onPin}/>; })}</div>;
}

export function FollowupChips({ payload, onAsk, disabled = false }) {
  const items = followupList(payload);
  if (!items.length || !onAsk) return null;
  return <div className="followup-chips" aria-label="Suggested follow-up questions">
    <span className="followup-label"><Sparkles size={13}/>Ask next</span>{items.map(text => <button key={text} disabled={disabled} onClick={() => onAsk(text)}>{text}</button>)}
  </div>;
}

export default AnswerCards;
