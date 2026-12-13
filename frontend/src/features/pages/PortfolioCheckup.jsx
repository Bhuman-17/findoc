import { useCallback, useEffect, useRef, useState } from 'react';
import { Area, AreaChart, Bar, BarChart, CartesianGrid, Cell, Legend, Line, LineChart, Pie, PieChart, ResponsiveContainer, Scatter,
  ScatterChart, Tooltip, XAxis, YAxis, ZAxis } from 'recharts';
import { Check, ChevronDown, Download, FileDown, Plus, Save, Sparkles, Trash2, Upload, Workflow } from 'lucide-react';
import { deletePageHistoryItem, deleteSavedPortfolio, downloadPortfolioTemplate, getPageHistoryItem, getPortfolioSample, listPageHistory,
  namePageHistoryItem, parseHoldingsFile, startPortfolioCheckupNamed, getUserMemory } from '../../services/api';
import { Card, CardError, Skeleton, StreamText, WorkingStatus, usePageJob, when } from './PageParts';
import { PORTFOLIO_EXAMPLES, inr, num, parseTyped, pct, rebalanceText, scoreBand } from './pageData.mjs';
import './pages.css';
import HistoryPanel from '../v1/HistoryPanel.jsx';
import AskAboutThis from './AskAboutThis.jsx';
import { AgentsLine, SplitLayout, useChartAnim } from '../v1/V1Parts.jsx';

const PALETTE = ['var(--pg-c1)', 'var(--pg-c2)', 'var(--pg-c3)', 'var(--pg-c4)', 'var(--pg-c5)', 'var(--pg-c6)', 'var(--pg-c7)', 'var(--pg-c8)'];
const tip = { background: 'var(--a-panel)', border: '1px solid var(--a-line-2)', borderRadius: 10, color: 'var(--a-text)' };
const blank = () => ({ name: '', amount: '', quantity: '', pct: '' });
const toNum = v => (v === '' || v == null ? null : Number(String(v).replace(/[,₹\s]/g, '')));

function Donut({ title, rows }) {
  const data = (rows || []).map(r => ({ name: r.label, value: r.pct }));
  return <Card title={title}>
    {!data.length ? <p className="pg-note">No data.</p> : <div className="pg-donut">
      <ResponsiveContainer width="100%" height={170}><PieChart><Pie data={data} dataKey="value" nameKey="name" innerRadius={46} outerRadius={72} paddingAngle={1}>
        {data.map((_, i) => <Cell key={i} fill={PALETTE[i % PALETTE.length]}/>)}</Pie><Tooltip contentStyle={tip} formatter={v => `${Number(v).toFixed(1)}%`}/></PieChart></ResponsiveContainer>
      <ul className="pg-legend">{data.map((d, i) => <li key={d.name}><i style={{ background: PALETTE[i % PALETTE.length] }}/>{d.name}<b>{d.value.toFixed(1)}%</b></li>)}</ul>
    </div>}
  </Card>;
}

function Ring({ score }) {
  const band = scoreBand(score), r = 44, c = 2 * Math.PI * r, dash = (Math.max(0, Math.min(100, score)) / 100) * c;
  return <svg className={`pg-ring ${band}`} width="112" height="112" viewBox="0 0 112 112" role="img" aria-label={`Health score ${score} out of 100`}>
    <circle cx="56" cy="56" r={r} className="track" strokeWidth="10" fill="none"/>
    <circle cx="56" cy="56" r={r} className="fill" strokeWidth="10" fill="none" strokeDasharray={`${dash} ${c}`} strokeLinecap="round" transform="rotate(-90 56 56)"/>
    <text x="56" y="62" textAnchor="middle" className="num">{score}</text></svg>;
}

export default function PortfolioCheckup({ onBoard, onOpenPolicy }) {
  const [rows, setRows] = useState([blank(), blank(), blank()]);
  const [typed, setTyped] = useState('');
  const [risk, setRiskState] = useState('medium');
  const [riskNote, setRiskNote] = useState('');
  const riskEdited = useRef(false);
  const setRisk = value => { riskEdited.current = true; setRiskState(value); setRiskNote(''); };
  useEffect(() => {
    let active = true;
    getUserMemory().then(data => {
      const saved = data.available && data.items?.find(item => item.key === 'risk_profile')?.value;
      const mapped = { conservative: 'low', moderate: 'medium', aggressive: 'high' }[saved];
      if (active && !riskEdited.current && mapped) {
        setRiskState(mapped); setRiskNote(`Using your saved ${saved} risk profile. You can change it here.`);
      }
    }).catch(() => {}); // Optional memory never blocks a portfolio review.
    return () => { active = false; };
  }, []);
  const [extra, setExtra] = useState('');
  const [note, setNote] = useState('');
  const [range, setRange] = useState('3Y');
  const [saved, setSaved] = useState('');
  const file = useRef(null);
  const { job, busy, error, start, stop, retry, reset, show, sections, errors } = usePageJob();
  const [editing, setEditing] = useState(true);
  const anim = useChartAnim();
  const [activeName, setActiveName] = useState('');
  const [saveName, setSaveName] = useState('');
  // History: My portfolios (named), Past check-ups (all), newest first; open instantly, re-check, delete.
  const [history, setHistory] = useState({ items: [], portfolios: [] });
  const loadHistory = useCallback(() => listPageHistory('portfolio').then(r => setHistory({ items: r.items || [], portfolios: r.portfolios || [] })).catch(() => {}), []);
  useEffect(() => { loadHistory(); }, [loadHistory]);
  useEffect(() => { if (job?.status === 'completed' && job?.history_id && !job?.stored) loadHistory(); }, [job?.status, job?.history_id, job?.stored, loadHistory]);

  const holdings = rows.map(r => ({ name: r.name.trim(), amount: toNum(r.amount), quantity: toNum(r.quantity), pct: toNum(r.pct) }))
    .filter(r => r.name && (r.amount || r.quantity || r.pct));
  const setRow = (i, k, v) => setRows(rs => rs.map((r, j) => (j === i ? { ...r, [k]: v } : r)));
  const fill = list => setRows([...list.map(h => ({ name: h.name || '', amount: h.amount ?? '', quantity: h.quantity ?? '', pct: h.pct ?? '' })), blank()]);
  function applyTyped() {
    const parsed = parseTyped(typed);
    const bad = parsed.filter(p => p.error);
    fill(parsed.filter(p => !p.error));
    setNote(bad.length ? `Couldn't read: ${bad.map(b => b.name).join(', ')}. ${bad[0].error}` : `Added ${parsed.length} holdings. Check them below.`);
  }
  async function onFile(f) {
    if (!f) return;
    setNote('Reading your file…');
    try { const out = await parseHoldingsFile(f); fill(out.holdings); setNote(`Read ${out.holdings.length} holdings from your ${out.format}${out.skipped_rows ? ` (${out.skipped_rows} rows skipped)` : ''}.`); }
    catch (e) { setNote(e.message || 'That file could not be read.'); }
  }
  async function sample() { const s = await getPortfolioSample(); fill(s.holdings); setRisk(s.risk || 'medium'); setNote('Sample portfolio loaded: press “Check my portfolio”.'); }
  const run = () => { setSaved(''); start(() => startPortfolioCheckupNamed(holdings, risk, toNum(extra))); };
  async function runExample(key) {
    try { const ex = await getPortfolioSample(key); fill(ex.holdings); setRisk(ex.risk || 'medium'); setExtra(''); setSaved('');
      setNote(`${ex.label} loaded and checked.`); await start(() => startPortfolioCheckupNamed(ex.holdings, ex.risk || 'medium', null)); }
    catch (e) { setNote(e.message || 'Could not load that example.'); }
  }
  async function save() {
    const name = saveName.trim();
    if (!name || !job?.history_id) return;
    try { await namePageHistoryItem(job.history_id, name); setSaved(`Saved as “${name}”. Find it under My portfolios.`); loadHistory(); }
    catch (e) { setSaved(e.message || 'Could not save.'); }
  }
  async function openStored(it) {
    try { const item = await getPageHistoryItem(it.id || it.last_id); fill(item.inputs?.holdings || []); setRisk(item.inputs?.risk || 'medium');
      setExtra(item.inputs?.extra_inr ? String(item.inputs.extra_inr) : ''); setSaved(''); setEditing(false);
      setActiveName(item.named ? item.title : (it.name || '')); show(item); }
    catch (e) { setNote(e.message || 'Could not open this check-up.'); }
  }
  async function recheck(it) {
    try { const item = await getPageHistoryItem(it.id || it.last_id); const inp = item.inputs || {};
      fill(inp.holdings || []); setRisk(inp.risk || 'medium'); setSaved('');
      await start(() => startPortfolioCheckupNamed(inp.holdings, inp.risk, inp.extra_inr || null, it.name || inp.name || null)); }
    catch (e) { setNote(e.message || 'Could not re-check this portfolio.'); }
  }
  async function removeStored(it) {
    if (!window.confirm(`Delete the check-up "${it.title}"?`)) return;
    await deletePageHistoryItem(it.id).catch(() => {}); loadHistory();
  }
  async function removePortfolio(pf) {
    if (!window.confirm(`Delete the saved portfolio "${pf.name}" and its ${pf.checkups} check-up(s)?`)) return;
    await deleteSavedPortfolio(pf.name).catch(() => {}); loadHistory();
  }
  const s = sections.summary, perf = sections.performance, done = job?.status === 'completed';
  const newCheck = () => { reset(); setRows([blank(), blank(), blank()]); setExtra(''); setSaved(''); setNote(''); setActiveName(''); setEditing(true); };
  const total = holdings.reduce((a, h) => a + (h.amount || 0), 0) || (s?.holdings || []).reduce((a, h) => a + (h.amount || 0), 0);
  const asOf = (s?.holdings || []).map(h => h.price_as_of).filter(Boolean).sort().pop();
  // vs last check: the previous stored check-up of the same portfolio (same name), newest first.
  const current = history.items.find(i => i.id === job?.history_id);
  const prev = current ? history.items.slice(history.items.indexOf(current) + 1).find(i => i.title === current.title && i.score != null) : null;
  const delta = s?.score != null && prev ? Math.round(s.score - prev.score) : null;
  const bandLabel = v => (v == null ? '' : v >= 80 ? 'Good' : v >= 60 ? 'Fair' : 'Weak');
  const bandTone = v => (v == null ? '' : v >= 80 ? 'good' : v >= 60 ? 'warn' : 'bad');
  const board = sections.board_request;
  const boardText = board ? rebalanceText({ risk: board.risk, total: board.total_inr || 0, holdings: board.holdings || [], extra: toNum(extra) || 0 }) : '';

  return <div className="pg-page pg-portfolio v1-portfolio" aria-labelledby="pc-title">
    <SplitLayout label="Portfolio check-up" side={<HistoryPanel source="portfolio" title="Check-up history" newLabel="+ New check" onNew={newCheck}
      activeId={job?.history_id} onOpen={it => openStored(it)} onDeleted={() => loadHistory()}
      refreshKey={`${history.items.map(i => i.id).join('|')}:${job?.history_id || ''}`} emptyText="Your check-ups appear here, newest first."/>}>
    <header className="pg-head"><div><h1 id="pc-title">Portfolio check-up</h1><p>Add what you own and get a health check with clear suggestions.</p></div></header>
    <section className="pg-card" aria-label="My portfolios">
      <div className="pg-card-head"><h2>My portfolios</h2><button type="button" className="v1-btn v1-btn-sm" onClick={newCheck}><Plus size={14} aria-hidden="true"/> Add portfolio</button></div>
      {!history.portfolios.length ? <p className="pg-note">Run a check-up, then save it with a name to keep it here with its latest health score.</p> :
        <div className="v1-pf-cards">{history.portfolios.map(pf => <button type="button" key={pf.name} className={`v1-pf-card ${activeName === pf.name ? 'active' : ''}`}
          aria-pressed={activeName === pf.name} onClick={() => { setActiveName(pf.name); openStored(pf); }}>
          <span className="v1-muted">{pf.name}</span>
          <strong>{pf.value != null ? inr(pf.value) : `${pf.checkups} check-up${pf.checkups === 1 ? '' : 's'}`}</strong>
          <span className="v1-row">{pf.last_score != null && <span className={`v1-pill ${bandTone(pf.last_score)}`}>{Math.round(pf.last_score)} · {bandLabel(pf.last_score)}</span>}<span className="v1-muted">{when(pf.last_at)}</span></span>
        </button>)}</div>}
    </section>
    <section className="pg-card v1-pf-bar" aria-label="Holdings">
      <div className="v1-row v1-pf-bar-top">
        <strong>{activeName || 'Your portfolio'} · {holdings.length} holding{holdings.length === 1 ? '' : 's'}{total ? ` · ${inr(total)}` : ''}</strong>
        <span className="v1-muted">risk level {risk[0].toUpperCase() + risk.slice(1)}{asOf ? ` · prices as of ${asOf}` : ''}</span>
        <button type="button" className="v1-btn v1-btn-sm v1-pf-edit" aria-expanded={editing} onClick={() => setEditing(v => !v)}>Edit holdings <ChevronDown size={13} aria-hidden="true" className={editing ? 'v1-rot' : ''}/></button>
      </div>
      <div className="v1-row">
        <button type="button" className="v1-btn v1-btn-sm" onClick={() => file.current?.click()}><Upload size={14} aria-hidden="true"/> Upload Excel / broker export</button>
        <input ref={file} type="file" hidden accept=".csv,.xlsx,.xlsm,.txt" onChange={e => { onFile(e.target.files?.[0]); e.target.value = ''; }}/>
        {!editing && <button type="button" className="v1-btn v1-primary" disabled={busy || !holdings.length} onClick={run}>{busy ? 'Checking…' : job ? 'Re-check' : 'Check my portfolio'}</button>}
        {activeName && <button type="button" className="v1-btn v1-btn-sm" onClick={() => removePortfolio(history.portfolios.find(pf => pf.name === activeName) || { name: activeName, checkups: 1 })}>Delete this portfolio</button>}
      </div>
    </section>
    {editing && <Card className="pg-inputs" title="Your holdings">
      <label className="pg-field wide"><span>Type them in one line (₹ amount, quantity or %)</span>
        <div className="pg-inline"><input value={typed} placeholder="Reliance ₹3 lakh, Titan 20, Nippon India Small Cap Fund ₹1 lakh" onChange={e => setTyped(e.target.value)}
          onKeyDown={e => { if (e.key === 'Enter') { e.preventDefault(); applyTyped(); } }}/>
          <button type="button" className="pg-btn" disabled={!typed.trim()} onClick={applyTyped}>Add</button></div></label>
      <div className="pg-table-wrap"><table className="pg-table pg-edit"><thead><tr><th scope="col">Holding</th><th scope="col">Amount (₹)</th><th scope="col">Quantity</th><th scope="col">Weight (%)</th><th scope="col"><span className="sr">Remove</span></th></tr></thead>
        <tbody>{rows.map((r, i) => <tr key={i}>
          <td><input aria-label={`Holding ${i + 1} name`} value={r.name} placeholder="Stock, ETF or fund" onChange={e => setRow(i, 'name', e.target.value)}/></td>
          <td><input aria-label={`Holding ${i + 1} amount`} inputMode="decimal" value={r.amount} onChange={e => setRow(i, 'amount', e.target.value)}/></td>
          <td><input aria-label={`Holding ${i + 1} quantity`} inputMode="decimal" value={r.quantity} onChange={e => setRow(i, 'quantity', e.target.value)}/></td>
          <td><input aria-label={`Holding ${i + 1} weight`} inputMode="decimal" value={r.pct} onChange={e => setRow(i, 'pct', e.target.value)}/></td>
          <td><button type="button" className="pg-icon-btn" aria-label={`Remove holding ${i + 1}`} onClick={() => setRows(rs => rs.filter((_, j) => j !== i))}><Trash2 size={14}/></button></td></tr>)}</tbody></table></div>
      <div className="pg-actions">
        <button type="button" className="pg-btn ghost" onClick={() => setRows(rs => [...rs, blank()])}><Plus size={14}/> Add a row</button>
        <button type="button" className="pg-btn ghost" onClick={() => file.current?.click()}><Upload size={14}/> Upload Excel/CSV or broker export</button>
        <button type="button" className="pg-btn ghost" onClick={() => downloadPortfolioTemplate().catch(e => setNote(e.message))}><Download size={14}/> Template</button>
        <button type="button" className="pg-btn ghost" onClick={() => sample().catch(e => setNote(e.message))}><Sparkles size={14}/> Try the sample</button>
      </div>
      <div className="pg-chips" role="group" aria-label="Sample portfolios"><span className="pg-meta">Try a sample:</span>
        {PORTFOLIO_EXAMPLES.map(([key, label]) => <button key={key} type="button" className="pg-chip" disabled={busy} onClick={() => runExample(key)}>{label}</button>)}</div>
      <p className="pg-note">Zerodha, Groww and Upstox holdings downloads work as they are. Quantities are valued at the live price.</p>
      {note && <p className="pg-note" role="status">{note}</p>}
      <div className="pg-row">
        <fieldset className="pg-risk"><legend>Your risk level</legend><div className="pg-seg" role="radiogroup">{['low', 'medium', 'high'].map(k => <button key={k} type="button" role="radio"
          aria-checked={risk === k} className={risk === k ? 'on' : ''} onClick={() => setRisk(k)}>{k[0].toUpperCase() + k.slice(1)}</button>)}</div>{riskNote && <p className="pg-note">{riskNote}</p>}</fieldset>
        <label className="pg-field"><span>Extra money to add (optional, ₹)</span><input inputMode="decimal" value={extra} placeholder="e.g. 200000" onChange={e => setExtra(e.target.value)}/></label>
        <button type="button" className="pg-btn primary" disabled={busy || !holdings.length} onClick={run}>{busy ? 'Checking…' : 'Check my portfolio'}</button>
      </div>
    </Card>}
    {job?.stored && <div className="pg-stored" role="status">Saved check-up from {when(job.created_at)}.
      <button type="button" className="pg-btn ghost small" onClick={() => recheck({ id: job.history_id })}>Re-check with today's prices</button></div>}
    {error && <CardError reason={error} onRetry={retry}/>}
    {job?.status !== 'completed' && <WorkingStatus job={job} busy={busy} onStop={stop} expected={15}/>}
    {errors.summary && <CardError reason={errors.summary}/>}
    {(busy || job) && <>
      {s ? <Card className="pg-health"><div className="pg-health-top"><Ring score={s.score}/><div><p className="v1-label">Health score</p><h2>{s.score}/100{delta != null && <span className={`v1-pill ${delta >= 0 ? 'good' : 'bad'} v1-delta`}>{delta >= 0 ? '+' : ''}{delta} vs last check</span>}</h2><StreamText text={s.sentence}/></div></div>
        <div className="pg-grid4">{s.tiles.map(t => <div key={t.label} className={`pg-tile ${t.status}`}><span>{t.label}</span><b>{t.value}</b></div>)}</div>
        {s.deductions?.length > 0 && <details className="pg-method"><summary>How the score is worked out</summary><ul>{s.deductions.map((d, i) => <li key={i}>{d.points} · {d.why}</li>)}</ul><p className="pg-note">Starts at 100; points come off for each issue.</p></details>}
      </Card> : busy && <Skeleton rows={4}/>}
      {sections.mix ? <div className="pg-grid3"><Donut title="By holding" rows={sections.mix.by_holding}/><Donut title="By sector" rows={sections.mix.by_sector}/><Donut title="By asset type" rows={sections.mix.by_asset}/></div>
        : busy && <div className="pg-grid3">{[0, 1, 2].map(i => <Skeleton key={i} kind="chart"/>)}</div>}
      {perf ? <div className="pg-two">
        <Card title="vs Nifty 50" meta="₹100 invested" action={<div className="pg-seg" role="group" aria-label="Period">{['1Y', '3Y', '5Y'].map(k => <button key={k} type="button" disabled={!perf.vs_nifty[k]}
          aria-pressed={range === k} className={range === k ? 'on' : ''} onClick={() => setRange(k)}>{k}</button>)}</div>}>
          {perf.vs_nifty[range] ? <><ResponsiveContainer width="100%" height={220}><LineChart data={perf.vs_nifty[range].portfolio.map((p, i) => ({ date: p.date, you: p.value, nifty: perf.vs_nifty[range].nifty[i]?.value }))}>
            <CartesianGrid strokeDasharray="3 3" vertical={false} stroke="var(--a-grid)"/><XAxis dataKey="date" tick={{ fill: 'var(--a-muted)', fontSize: 11 }} minTickGap={36} tickFormatter={v => v.slice(2, 7)} axisLine={false} tickLine={false}/>
            <YAxis domain={['auto', 'auto']} width={40} tick={{ fill: 'var(--a-muted)', fontSize: 11 }} axisLine={false} tickLine={false}/><Tooltip contentStyle={tip}/><Legend/>
            <Line {...anim(perf.vs_nifty[range].portfolio.length)} dataKey="you" name="Your mix" stroke="var(--pg-a)" strokeWidth={2} dot={false}/><Line {...anim(perf.vs_nifty[range].portfolio.length)} dataKey="nifty" name="Nifty 50" stroke="var(--pg-b)" strokeDasharray="5 3" strokeWidth={2} dot={false}/></LineChart></ResponsiveContainer>
            <p className="pg-takeaway">₹100 became ₹{num(perf.vs_nifty[range].portfolio_end, 0)} in your mix vs ₹{num(perf.vs_nifty[range].nifty_end, 0)} in the Nifty 50 over {range}.</p></>
            : <CardError reason="Not enough shared history for this period."/>}
          <p className="pg-note">{perf.method}</p>
        </Card>
        <Card title="Risk vs return" meta="last 3 years, a year">
          {perf.risk_return?.length ? <ResponsiveContainer width="100%" height={240}><ScatterChart margin={{ top: 8, right: 12, bottom: 8, left: 0 }}>
            <CartesianGrid strokeDasharray="3 3" stroke="var(--a-grid)"/><XAxis type="number" dataKey="vol_pct" name="Ups and downs (volatility)" unit="%" tick={{ fill: 'var(--a-muted)', fontSize: 11 }}/>
            <YAxis type="number" dataKey="cagr_pct" name="Return" unit="%" width={44} tick={{ fill: 'var(--a-muted)', fontSize: 11 }}/><ZAxis range={[70, 70]}/>
            <Tooltip contentStyle={tip} formatter={(v, n) => [`${Number(v).toFixed(1)}%`, n]} labelFormatter={() => ''}/>
            {['holding', 'portfolio', 'benchmark'].map((k, i) => <Scatter key={k} name={k === 'holding' ? 'Holdings' : k === 'portfolio' ? 'Your mix' : 'Nifty 50'}
              data={perf.risk_return.filter(r => r.kind === k && r.vol_pct != null && r.cagr_pct != null)} fill={['var(--pg-c2)', 'var(--pg-a)', 'var(--pg-b)'][i]} shape={k === 'holding' ? 'circle' : k === 'portfolio' ? 'star' : 'diamond'}/>)}
            <Legend/></ScatterChart></ResponsiveContainer> : <CardError reason="Not enough history to measure risk."/>}
          <ul className="pg-mini">{(perf.risk_return || []).map(r => <li key={r.label}><span>{r.label}</span><b>{pct(r.cagr_pct, { digits: 1 })}</b><small>{r.vol_pct != null ? `${r.vol_pct.toFixed(1)}% swings` : '—'}</small></li>)}</ul>
        </Card>
      </div> : busy && <div className="pg-two"><Skeleton kind="chart"/><Skeleton kind="chart"/></div>}
      {perf && <div className="pg-two">
        <Card title="Worst falls (drawdown)" meta={perf.drawdown?.window}>
          {perf.drawdown?.portfolio?.length ? <><ResponsiveContainer width="100%" height={190}><AreaChart data={perf.drawdown.portfolio.map((p, i) => ({ date: p.date, you: p.value, nifty: perf.drawdown.nifty[i]?.value }))}>
            <CartesianGrid strokeDasharray="3 3" vertical={false} stroke="var(--a-grid)"/><XAxis dataKey="date" tick={{ fill: 'var(--a-muted)', fontSize: 11 }} minTickGap={36} tickFormatter={v => v.slice(2, 7)} axisLine={false} tickLine={false}/>
            <YAxis width={40} unit="%" tick={{ fill: 'var(--a-muted)', fontSize: 11 }} axisLine={false} tickLine={false}/><Tooltip contentStyle={tip} formatter={v => `${Number(v).toFixed(1)}%`}/>
            <Area {...anim(perf.drawdown.portfolio.length)} dataKey="you" name="Your mix" stroke="var(--pg-neg)" fill="var(--pg-neg)" fillOpacity={0.18}/><Line {...anim(perf.drawdown.portfolio.length)} dataKey="nifty" name="Nifty 50" stroke="var(--pg-b)" dot={false}/></AreaChart></ResponsiveContainer>
            <p className="pg-takeaway">Worst fall {pct(perf.drawdown.worst_pct, { sign: false, digits: 1 })} vs {pct(perf.drawdown.nifty_worst_pct, { sign: false, digits: 1 })} for the Nifty 50.</p></>
            : <CardError reason="Not enough history."/>}
        </Card>
        <Card title="Who helped, who hurt" meta="last year, points of your return">
          {perf.contributors?.length ? <ResponsiveContainer width="100%" height={Math.max(160, perf.contributors.length * 32)}><BarChart layout="vertical" data={perf.contributors} margin={{ left: 8, right: 16 }}>
            <XAxis type="number" tick={{ fill: 'var(--a-muted)', fontSize: 11 }}/><YAxis type="category" dataKey="label" width={150} tick={{ fill: 'var(--a-soft)', fontSize: 12 }}/>
            <Tooltip contentStyle={tip} formatter={v => `${Number(v).toFixed(2)} pts`}/><Bar dataKey="contribution_pts" name="Contribution">{perf.contributors.map((c, i) => <Cell key={i} fill={c.contribution_pts >= 0 ? 'var(--pg-pos)' : 'var(--pg-neg)'}/>)}</Bar></BarChart></ResponsiveContainer>
            : <CardError reason="Not enough history."/>}
        </Card>
      </div>}
      {sections.cards && <Card title="Risks and gaps"><div className="pg-flags">{sections.cards.map((c, i) => <div key={i} className={`pg-flag ${c.status}`}><b>{c.title}</b><span>{c.text}</span></div>)}</div></Card>}
      {sections.policy ? <Card title="Policy check" meta={<button type="button" className="pg-src" onClick={() => onOpenPolicy?.(sections.policy.source.policy_id, sections.policy.source.page)}>{sections.policy.source.label}</button>}>
        <div className="pg-table-wrap"><table className="pg-table"><thead><tr><th scope="col">Holding</th><th scope="col" className="r">Weight</th><th scope="col" className="r">Limit</th><th scope="col">Status</th></tr></thead>
          <tbody>{sections.policy.checks.map(c => <tr key={c.holding}><td>{c.holding}</td><td className="r">{c.weight_pct.toFixed(1)}%</td><td className="r">{c.limit_pct}%</td>
            <td><span className={`pg-pill ${c.status}`}>{c.status === 'red' ? 'Over the limit' : c.status === 'amber' ? 'Near the limit' : c.status === 'green' ? 'Within' : 'Fund or ETF'}</span>{c.note && <small className="pg-meta"> {c.note}</small>}</td></tr>)}</tbody></table></div>
        <p className="pg-note">{sections.policy.checks[0]?.rule}. Limits are FinDoc's reference policy pack, not a regulator's.</p>
      </Card> : busy && <Skeleton rows={5}/>}
      {(sections.going_well || sections.to_consider) && <div className="pg-grid2">
        <Card title="What's going well"><ul className="pg-list good">{(sections.going_well || []).map((t, i) => <li key={i}>{t}</li>)}</ul></Card>
        <Card title="What to consider" meta="a research view, not buy or sell orders"><ul className="pg-list">{(sections.to_consider || []).map((t, i) => <li key={i}>{t}</li>)}</ul></Card>
      </div>}
      {sections.critic && <p className="pg-critic"><Check size={14} aria-hidden="true"/> {sections.critic.note}</p>}
      {done && <AskAboutThis jobId={job?.stored ? null : job?.job_id} historyId={job?.history_id} label="this check-up"
        examples={['Pie chart of my sector weights', 'Which holding is riskiest?', 'What if I sell ITC?']}/>}
      {done && <Card title="Next"><div className="pg-actions">
        <button type="button" className="pg-btn primary" onClick={() => onBoard(boardText)}><Workflow size={15}/> Ask the Investment Board for a rebalance plan</button>
        <label className="pg-field pg-save"><span className="sr">Portfolio name</span>
          <input value={saveName} placeholder="Name this portfolio" onChange={e => setSaveName(e.target.value)}/></label>
        <button type="button" className="pg-btn" disabled={!saveName.trim() || !job?.history_id} onClick={save}><Save size={15}/> Save portfolio</button>
        <button type="button" className="pg-btn" onClick={() => window.print()}><FileDown size={15}/> Download PDF</button>
        {saved && <span className="pg-note" role="status">{saved}</span>}
      </div></Card>}
    </>}
    {job?.agents?.length > 0 && <AgentsLine done={done} agents={job.agents} seconds={job.elapsed_s} steps={job.steps || []}/>}
    </SplitLayout>
  </div>;
}
