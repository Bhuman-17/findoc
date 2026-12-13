import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import { MessageSquarePlus, RefreshCw } from 'lucide-react';
import { getMarketsToday, getPriceHistory } from '../../services/api';
import { Card, CardError, Skeleton, Sparkline } from './PageParts';
import { AgentsLine } from '../v1/V1Parts.jsx';
import { arrow, direction, heat, num, pct } from './pageData.mjs';
import { marketHeader, refreshFeedback } from './marketStatus.mjs';
import './pages.css';

const RANGES = [['1D', 0], ['1W', 7], ['1M', 31], ['1Y', 366]];
const FILTERS = ['All', 'Markets', 'Economy', 'Companies', 'Global'];

function Ticker({ items }) {
  if (!items?.length) return null;
  const row = items.map(t => <span key={t.key} className="pg-tick" title={t.note || t.unit}>
    <strong>{t.label}</strong> {t.key === 'INR=X' || t.key === 'BZ=F' ? num(t.value) : num(t.value, t.value > 1000 ? 0 : 2)}{' '}
    <span className={direction(t.change_pct)}>{arrow(t.change_pct)} {pct(t.change_pct, { sign: false })}</span></span>);
  return <div className="pg-ticker" aria-label="Market ticker"><div className="pg-ticker-track">{row}<span aria-hidden="true" className="pg-ticker-dup">{row}</span></div></div>;
}

function IndexCard({ card, open, onOpen }) {
  const up = (card.change_pct ?? 0) >= 0;
  return <button type="button" className={`pg-kpi ${open ? 'open' : ''}`} aria-expanded={open} onClick={onOpen}>
    <span className="pg-kpi-label">{card.label}</span>
    <span className="pg-kpi-value">{num(card.price)}</span>
    <span className={direction(card.change_pct)}>{arrow(card.change_pct)} {num(card.change)} ({pct(card.change_pct)})</span>
    <Sparkline points={card.intraday || []} up={up}/>
  </button>;
}

function IndexChart({ card }) {
  const [range, setRange] = useState('1D');
  const [series, setSeries] = useState(null);
  const [error, setError] = useState('');
  useEffect(() => {
    let live = true;
    const days = RANGES.find(r => r[0] === range)[1];
    setError('');
    if (!days) { setSeries((card.intraday || []).map(p => ({ x: p.time, v: p.value }))); return undefined; }
    setSeries(null);
    getPriceHistory(card.symbol, days).then(h => {
      if (!live) return;
      if (!h.available) { setError(h.reason || 'History unavailable right now.'); return; }
      setSeries(h.series.map(p => ({ x: p.date.slice(5), v: p.close })));
    }).catch(() => live && setError('History unavailable right now.'));
    return () => { live = false; };
  }, [range, card]);
  return <Card title={`${card.label} · ${range}`} className="pg-wide" action={<div className="pg-seg" role="group" aria-label="Chart range">
    {RANGES.map(([r]) => <button key={r} type="button" aria-pressed={range === r} className={range === r ? 'on' : ''} onClick={() => setRange(r)}>{r}</button>)}</div>}>
    {error ? <CardError reason={error}/> : !series ? <Skeleton kind="chart"/> :
      <ResponsiveContainer width="100%" height={220}><LineChart data={series} margin={{ top: 8, right: 8, left: 0, bottom: 0 }}>
        <CartesianGrid strokeDasharray="3 3" vertical={false} stroke="var(--a-grid)"/>
        <XAxis dataKey="x" tick={{ fill: 'var(--a-muted)', fontSize: 11 }} minTickGap={28} axisLine={false} tickLine={false}/>
        <YAxis domain={['auto', 'auto']} tick={{ fill: 'var(--a-muted)', fontSize: 11 }} width={64} axisLine={false} tickLine={false}
          tickFormatter={v => Number(v).toLocaleString('en-IN', { maximumFractionDigits: 0 })}/>
        <Tooltip contentStyle={{ background: 'var(--a-panel)', border: '1px solid var(--a-line-2)', borderRadius: 10, color: 'var(--a-text)' }}
          formatter={v => [Number(v).toLocaleString('en-IN', { maximumFractionDigits: 2 }), card.label]}/>
        <Line isAnimationActive={false} type="monotone" dataKey="v" stroke="var(--a-accent)" strokeWidth={2} dot={false}/>
      </LineChart></ResponsiveContainer>}
    <p className="pg-note">Index points · Yahoo Finance public chart data (delayed) · {range === '1D' ? '5-minute values today' : 'daily closes'}</p>
  </Card>;
}

function Movers({ title, rows, list }) {
  return <Card title={title} meta={list}>
    {!rows?.length ? <p className="pg-note">No {title.toLowerCase().includes('gain') ? 'gainers' : 'losers'} right now.</p> :
      <table className="pg-table"><thead><tr><th scope="col">Stock</th><th scope="col" className="r">Price</th><th scope="col" className="r">Change</th></tr></thead>
        <tbody>{rows.map(m => <tr key={m.symbol}><td>{m.name}</td><td className="r">₹{num(m.price)}</td>
          <td className={`r ${direction(m.change_pct)}`}>{arrow(m.change_pct)} {pct(m.change_pct, { sign: false })}</td></tr>)}</tbody></table>}
  </Card>;
}

export default function MarketsToday({ onAsk }) {
  const [data, setData] = useState(null);
  const [error, setError] = useState('');
  const [open, setOpen] = useState(null);
  const [filter, setFilter] = useState('All');
  const [movers, setMovers] = useState('gainers');   // Mobile v3.1: phones show one list at a time
  const tries = useRef(0);
  const inFlight = useRef(false);
  const [loading, setLoading] = useState(false);
  const [checkedAt, setCheckedAt] = useState(null);
  const [now, setNow] = useState(Date.now());
  const load = useCallback(async () => {
    if (inFlight.current) return null;
    inFlight.current = true;
    setLoading(true);
    try { const d = await getMarketsToday(); setData(d); setCheckedAt(Date.now()); setNow(Date.now()); setError(''); return d; }
    catch (e) { setCheckedAt(null); setError(e.message || 'Markets data is unavailable right now.'); return null; }
    finally { inFlight.current = false; setLoading(false); }
  }, []);
  useEffect(() => {
    const timer = setInterval(() => setNow(Date.now()), 10000);
    return () => clearInterval(timer);
  }, []);
  useEffect(() => {
    let live = true, t;
    const tick = async () => {
      const d = await load();
      if (!live) return;
      // News fills in a few seconds after first start; prices refresh every minute.
      const wait = d?.news_loading && tries.current++ < 8 ? 5000 : 60000;
      t = setTimeout(tick, wait);
    };
    tick();
    return () => { live = false; clearTimeout(t); };
  }, [load]);
  const news = useMemo(() => (data?.news || []).filter(n => filter === 'All' || n.category === filter), [data, filter]);
  const card = data?.cards?.find(c => c.symbol === open);
  const feedback = refreshFeedback({ loading, checkedAt, error, status: data?.market_status, now });
  return <div className="pg-page" aria-labelledby="mt-title">
    <header className="pg-head"><div><h1 id="mt-title">Markets today</h1><p>Today's market at a glance: what moved, and why.</p></div>
      <span className="pg-meta">{marketHeader(data)}
        <button type="button" className="pg-icon-btn" aria-label="Refresh" aria-busy={loading} disabled={feedback.disabled} onClick={load}><RefreshCw size={14} className={feedback.spinning ? 'mt-refresh-spin' : ''}/></button>
        <span role="status">{[feedback.text, feedback.closedNote, feedback.cachedNote].filter(Boolean).join(' · ')}</span></span></header>
    {error && <CardError reason={error} onRetry={load}/>}
    {!data && !error ? <><Skeleton kind="ticker" rows={1}/><div className="pg-grid4">{[0, 1, 2, 3].map(i => <Skeleton key={i} kind="kpi" rows={3}/>)}</div>
      <div className="pg-two"><Skeleton rows={6}/><Skeleton rows={8}/></div></> : data && <>
      <Ticker items={data.ticker}/>
      <div className="pg-grid4">{(data.cards || []).map(c => <IndexCard key={c.symbol} card={c} open={open === c.symbol}
        onOpen={() => setOpen(o => (o === c.symbol ? null : c.symbol))}/>)}</div>
      {!data.cards?.length && <CardError reason="Index prices are unavailable from the public source right now." onRetry={load}/>}
      {card && <IndexChart card={card}/>}
      <div className="pg-two">
        <div className="pg-col">
          <div className="mv31-seg" role="group" aria-label="Top movers">
            {[['gainers', 'Gainers'], ['losers', 'Losers']].map(([k, l]) => <button type="button" key={k} aria-pressed={movers === k} onClick={() => setMovers(k)}>{l}</button>)}
          </div>
          <div className={`pg-grid2 mv31-show-${movers}`}><Movers title="Top gainers · Nifty 50" rows={data.gainers}/><Movers title="Top losers · Nifty 50" rows={data.losers}/></div>
          <Card title="Sector moves today" meta="colour shows size of move; number shows the change">
            {data.sectors?.length ? <div className="pg-heat">{data.sectors.map(s => <div key={s.symbol} className={`pg-heat-tile ${heat(s.change_pct)}`}>
              <strong>{s.label}</strong><span>{arrow(s.change_pct)} {pct(s.change_pct)}</span></div>)}</div> : <p className="pg-note">Sector indices are unavailable right now.</p>}
          </Card>
        </div>
        <Card title="Top finance news" meta="dated, original publishers" className="pg-news">
          <div className="pg-chips" role="group" aria-label="News filter">{FILTERS.map(f => <button key={f} type="button" className={`pg-chip ${filter === f ? 'on' : ''}`}
            aria-pressed={filter === f} onClick={() => setFilter(f)}>{f}</button>)}</div>
          <div className="pg-news-list" tabIndex={0} aria-label="News list">
            {data.news_loading && !news.length ? <><Skeleton rows={3}/><Skeleton rows={3}/></> :
              !news.length ? <p className="pg-note">No dated {filter === 'All' ? '' : filter.toLowerCase() + ' '}headlines from trusted publishers this week.</p> :
              news.map(n => <article key={n.url} className="pg-news-item">
                <div className="pg-news-meta"><span className="pg-chip static small">{n.category}</span><span className="pg-meta">{n.display_date || ''}{n.publisher ? ` · ${n.publisher}` : ''}</span></div>
                <a href={n.url} target="_blank" rel="noreferrer"><strong>{n.headline}</strong></a>
                {n.why_it_matters && <span className="pg-why">Why it matters: {n.why_it_matters}</span>}
              </article>)}
          </div>
        </Card>
      </div>
      <Card title="Ask about today">
        <div className="pg-chips">{(data.chips || []).map(q => <button key={q} type="button" className="pg-chip" onClick={() => onAsk(q)}><MessageSquarePlus size={14}/> {q}</button>)}</div>
      </Card>
      <AgentsLine done agents={data.agents || []} extra={`prices cached ${data.refresh?.prices_s || 60} s · movers ${Math.round((data.refresh?.movers_s || 300) / 60)} min · news ${Math.round((data.refresh?.news_s || 900) / 60)} min`}/>
      <p className="pg-note">{data.source}. Gold and silver are international prices converted to rupees (excluding import duty and GST). Not investment advice.</p>
    </>}
  </div>;
}
