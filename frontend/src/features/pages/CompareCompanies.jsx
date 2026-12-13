import { useCallback, useEffect, useMemo, useState } from 'react';
import { Bar, BarChart, CartesianGrid, Legend, Line, LineChart, PolarAngleAxis, PolarGrid, PolarRadiusAxis, Radar, RadarChart,
  ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import { ArrowRightLeft, Check, FileDown, Link2, MessageSquarePlus, Workflow } from 'lucide-react';
import { deletePageHistoryItem, getPageHistoryItem, listPageHistory, startCompareCompanies, startDocumentFromUrl, waitForIngestionJob } from '../../services/api';
import { plainError, plainStatus } from '../upload/uploadSteps.mjs';
import { Card, CardError, Skeleton, SourceChip, StreamText, WorkingStatus, usePageJob, when } from './PageParts';
import { COMPARE_EXAMPLES, changeTile, companyReports, docName, faceValue, faceWidths, mergeSeries, num, pct } from './pageData.mjs';
import './pages.css';
import HistoryPanel from '../v1/HistoryPanel.jsx';
import AskAboutThis from './AskAboutThis.jsx';
import { AgentsLine, SplitLayout, useChartAnim } from '../v1/V1Parts.jsx';

const MODES = [['report', 'From My reports'], ['link', 'Paste PDF link'], ['name', 'Use public data']];
const A_COLOR = 'var(--pg-a)', B_COLOR = 'var(--pg-b)';
const tip = { background: 'var(--a-panel)', border: '1px solid var(--a-line-2)', borderRadius: 10, color: 'var(--a-text)' };

function SlotInput({ id, label, slot, setSlot, reports, busy, onUpload }) {
  return <fieldset className="pg-slot v1-slot" disabled={busy}>
    <legend className="v1-label">{label}</legend>
    <div className="pg-seg" role="radiogroup" aria-label={`${label} input`}>{MODES.map(([m, l]) => <button key={m} type="button" role="radio"
      aria-checked={slot.mode === m} className={slot.mode === m ? 'on' : ''} onClick={() => setSlot({ ...slot, mode: m })}>{l}</button>)}
      {onUpload && <button type="button" className="v1-chip" onClick={onUpload}>Upload report</button>}</div>
    {slot.mode === 'name' && <label className="pg-field"><span>Company (public data)</span>
      <input id={`${id}-name`} value={slot.name || ''} placeholder="e.g. Asian Paints" onChange={e => setSlot({ ...slot, name: e.target.value })}/></label>}
    {slot.mode === 'report' && (reports.length ? <label className="pg-field"><span>Your report</span>
      <select value={slot.document_id || ''} onChange={e => setSlot({ ...slot, document_id: e.target.value })}>
        <option value="">Choose a company report</option>{reports.map(d => <option key={d.document_id} value={d.document_id}>{docName(d)}</option>)}</select></label>
      : <p className="pg-note">No company reports yet. Add one with “Add a document”, paste a PDF link, or type a name.</p>)}
    {slot.mode === 'link' && <label className="pg-field"><span>Public PDF link (up to 150 pages)</span>
      <input type="url" value={slot.url || ''} placeholder="https://…/results.pdf" onChange={e => setSlot({ ...slot, url: e.target.value })}/></label>}
    {slot.status && <p className="pg-note" aria-live="polite">{slot.status}</p>}
  </fieldset>;
}

function FaceOff({ rows, names }) {
  return <div className="pg-face" role="table" aria-label="Face-off">
    <div className="pg-face-row head" role="row"><span role="columnheader" className="a">{names.a}</span><span role="columnheader">Number</span><span role="columnheader" className="b">{names.b}</span></div>
    {rows.map(r => { const w = faceWidths(r); return <div className="pg-face-row" role="row" key={r.key}>
      <span role="cell" className="a"><b>{r.winner === 'a' && <Check size={13} aria-label="better"/>} {faceValue(r, 'a')}</b><span className="track"><i style={{ width: `${w.a}%` }} className="bar-a"/></span></span>
      <span role="cell" className="mid">{r.label}<small>{r.higher_is_better ? 'higher is better' : 'lower is better'}</small></span>
      <span role="cell" className="b"><span className="track"><i style={{ width: `${w.b}%` }} className="bar-b"/></span><b>{faceValue(r, 'b')} {r.winner === 'b' && <Check size={13} aria-label="better"/>}</b></span>
    </div>; })}
  </div>;
}

function ChartCard({ title, chart, names, kind, xKey = 'year', unit }) {
  const data = mergeSeries(chart?.a, chart?.b, xKey);
  const anim = useChartAnim();
  return <Card title={title} meta={unit}>
    {data.length < 2 ? <CardError reason={(chart?.reasons || []).join(' ') || 'Not enough history to draw this chart.'}/> :
      <ResponsiveContainer width="100%" height={210}>{kind === 'bar' ?
        <BarChart data={data} margin={{ top: 6, right: 6, left: 0, bottom: 0 }}><CartesianGrid strokeDasharray="3 3" vertical={false} stroke="var(--a-grid)"/>
          <XAxis dataKey={xKey} tick={{ fill: 'var(--a-muted)', fontSize: 11 }} axisLine={false} tickLine={false}/>
          <YAxis tick={{ fill: 'var(--a-muted)', fontSize: 11 }} width={58} axisLine={false} tickLine={false} tickFormatter={v => Number(v).toLocaleString('en-IN')}/>
          <Tooltip contentStyle={tip}/><Legend/>
          <Bar dataKey="a" name={names.a} fill={A_COLOR} radius={[4, 4, 0, 0]}/><Bar dataKey="b" name={names.b} fill={B_COLOR} radius={[4, 4, 0, 0]}/></BarChart> :
        <LineChart data={data} margin={{ top: 6, right: 6, left: 0, bottom: 0 }}><CartesianGrid strokeDasharray="3 3" vertical={false} stroke="var(--a-grid)"/>
          <XAxis dataKey={xKey} tick={{ fill: 'var(--a-muted)', fontSize: 11 }} minTickGap={30} axisLine={false} tickLine={false}
            tickFormatter={v => (xKey === 'date' ? String(v).slice(2, 7) : v)}/>
          <YAxis domain={['auto', 'auto']} tick={{ fill: 'var(--a-muted)', fontSize: 11 }} width={44} axisLine={false} tickLine={false}/>
          <Tooltip contentStyle={tip}/><Legend/>
          <Line {...anim(data.length * 2)} type="monotone" dataKey="a" name={names.a} stroke={A_COLOR} strokeWidth={2} dot={xKey !== 'date'} connectNulls/>
          <Line {...anim(data.length * 2)} type="monotone" dataKey="b" name={names.b} stroke={B_COLOR} strokeWidth={2} strokeDasharray="5 3" dot={xKey !== 'date'} connectNulls/></LineChart>}
      </ResponsiveContainer>}
    {chart?.takeaway && <p className="pg-takeaway">{chart.takeaway}</p>}
    {chart?.source && <p className="pg-note">Source: {chart.source}</p>}
  </Card>;
}

function WhatChanged({ data, onOpen }) {
  return <>
    <Card title={`What changed${data.before && data.after ? `: ${data.before} → ${data.after}` : ''}`} className="pg-wide">
      {!data.tiles?.length ? <p className="pg-note">No comparable numbers in both versions.</p> :
        <div className="pg-grid4">{data.tiles.map(t => { const c = changeTile(t); return <div key={t.label} className="pg-kpi static">
          <span className="pg-kpi-label">{t.label}</span>
          <span className="pg-kpi-value">{c.value}</span>
          <span className={c.dir}>{c.change}</span>
          <small className="pg-meta">was {c.was}{t.before_label ? ` (${t.before_label})` : ''}
            {t.after_page && <SourceChip source={{ label: `p.${t.after_page}`, page: t.after_page, document_id: data.after_document_id }} onOpen={onOpen}/>}</small>
        </div>; })}</div>}
      {data.note && <p className="pg-note">{data.note}</p>}
    </Card>
    <div className="pg-grid2">
      <Card title="New or bigger risks">{data.new_risks?.length ? <ul className="pg-list">{data.new_risks.map((r, i) => <li key={i}>{r.text}
        {r.page && <SourceChip source={{ label: `p.${r.page}`, page: r.page, document_id: r.document_id }} onOpen={onOpen}/>}</li>)}</ul>
        : <p className="pg-note">No new risk disclosed in the newer version.</p>}</Card>
      <Card title="Tone and guidance">{data.tone?.length ? <ul className="pg-list">{data.tone.map((r, i) => <li key={i}>{r.text}
        {r.page && <SourceChip source={{ label: `p.${r.page}`, page: r.page, document_id: r.document_id }} onOpen={onOpen}/>}</li>)}</ul>
        : <p className="pg-note">No change in outlook language was found.</p>}</Card>
    </div>
  </>;
}

export default function CompareCompanies({ documents = [], onAsk, onBoard, onOpenSource, onUpload, prefill }) {
  const reports = useMemo(() => companyReports(documents), [documents]);
  const [a, setA] = useState({ mode: 'name', name: '' });
  const [b, setB] = useState({ mode: 'name', name: '' });
  const [prep, setPrep] = useState('');
  const { job, busy, error, start, stop, retry, reset, show, sections, errors } = usePageJob();
  const [mode, setMode] = useState('stronger');      // 'stronger' or 'changed' (same company, two reports)
  // My reports → "Compare them": both slots filled with the two ticked documents.
  useEffect(() => { if (prefill?.a) { setA({ mode: 'report', document_id: prefill.a }); if (prefill.b) setB({ mode: 'report', document_id: prefill.b }); reset(); } }, [prefill]); // eslint-disable-line react-hooks/exhaustive-deps
  // History: recent comparisons, newest first; open instantly, refresh with latest data, delete.
  const [history, setHistory] = useState([]);
  const loadHistory = useCallback(() => listPageHistory('compare').then(r => setHistory(r.items || [])).catch(() => {}), []);
  useEffect(() => { loadHistory(); }, [loadHistory]);
  useEffect(() => { if (job?.status === 'completed' && job?.history_id && !job?.stored) loadHistory(); }, [job?.status, job?.history_id, job?.stored, loadHistory]);
  const slotFrom = (s, prev) => (s?.document_id ? { mode: 'report', document_id: s.document_id } : { mode: 'name', name: s?.name || '' });
  async function openStored(it) {
    try { const item = await getPageHistoryItem(it.id); setA(slotFrom(item.inputs?.a)); setB(slotFrom(item.inputs?.b)); show(item); }
    catch (e) { setPrep(e.message || 'Could not open this comparison.'); }
  }
  async function refreshStored(it) {
    try { const item = await getPageHistoryItem(it.id); setA(slotFrom(item.inputs?.a)); setB(slotFrom(item.inputs?.b));
      await start(() => startCompareCompanies(item.inputs.a, item.inputs.b)); }
    catch (e) { setPrep(e.message || 'Could not refresh this comparison.'); }
  }
  const ready = s => (s.mode === 'name' ? (s.name || '').trim().length > 1 : s.mode === 'report' ? !!s.document_id : /^https?:\/\//.test(s.url || ''));

  async function toSlot(s, set, label) {
    if (s.mode === 'name') return { name: s.name.trim() };
    if (s.mode === 'report') return { document_id: s.document_id, label: docName(reports.find(d => d.document_id === s.document_id)) };
    set(x => ({ ...x, status: 'Fetching the PDF…' }));
    const started = await startDocumentFromUrl(s.url.trim());
    const done = await waitForIngestionJob(started.job_id, j => set(x => ({ ...x, status: plainStatus(j) || 'Reading the report…' })));
    set(x => ({ ...x, status: 'Report ready.' }));
    return { document_id: done.result?.document_uid, label: label };
  }
  async function run() {
    setPrep('');
    try {
      const sa = await toSlot(a, setA, 'Report A');
      const sb = await toSlot(b, setB, 'Report B');
      await start(() => startCompareCompanies(sa, sb));
    } catch (e) { setPrep(plainError(e.message)); }
  }
  const sc = sections.scorecard, names = sc?.names || { a: sections.inputs?.a?.name || 'A', b: sections.inputs?.b?.name || 'B' };
  const whatChanged = sections.mode === 'what_changed';
  const done = job?.status === 'completed';
  const newComparison = () => { reset(); setA({ mode: 'name', name: '' }); setB({ mode: 'name', name: '' }); setPrep(''); setMode('stronger'); };
  const pickMode = m => { setMode(m); if (m === 'changed') { setA(x => ({ ...x, mode: 'report' })); setB(x => ({ ...x, mode: 'report' })); } };

  return <div className="pg-page pg-compare v1-compare" aria-labelledby="cc-title">
    <SplitLayout label="Compare companies" side={<HistoryPanel source="compare" title="Recent comparisons" newLabel="+ New" onNew={newComparison}
      activeId={job?.history_id} onOpen={it => openStored(it)} onDeleted={() => loadHistory()}
      refreshKey={`${history.map(i => i.id).join('|')}:${job?.history_id || ''}`} emptyText="Your comparisons appear here, newest first."/>}>
    <header className="pg-head"><div><h1 id="cc-title">Compare companies</h1><p>Put two companies side by side and see who is stronger, and why.</p></div></header>
    <div className="v1-cmp-slots">
      <SlotInput id="a" label={mode === 'changed' ? 'Older report' : 'Company A'} slot={a} setSlot={setA} reports={reports} busy={busy} onUpload={onUpload}/>
      <span className="pg-vs" aria-hidden="true">vs</span>
      <SlotInput id="b" label={mode === 'changed' ? 'Newer report' : 'Company B'} slot={b} setSlot={setB} reports={reports} busy={busy} onUpload={onUpload}/>
    </div>
    <div className="v1-row v1-cmp-actions">
      <div className="v1-row" role="radiogroup" aria-label="Comparison type">
        <button type="button" role="radio" className="v1-chip" aria-checked={mode === 'stronger'} aria-pressed={mode === 'stronger'} onClick={() => pickMode('stronger')}>Who is stronger</button>
        <button type="button" role="radio" className="v1-chip" aria-checked={mode === 'changed'} aria-pressed={mode === 'changed'} onClick={() => pickMode('changed')}>What changed (same company, two years)</button>
      </div>
      <button type="button" className="v1-btn v1-primary" disabled={busy || !ready(a) || !ready(b)} onClick={run}>{busy ? 'Comparing…' : 'Compare'}</button>
    </div>
    {mode === 'changed' && <p className="pg-note">Pick two reports of the same company (for example last year's and this year's annual report).</p>}
    <div className="pg-chips" role="group" aria-label="Examples"><span className="pg-meta">Try:</span>
        {COMPARE_EXAMPLES.map(([x, y]) => <button key={x + y} type="button" className="pg-chip" disabled={busy}
          onClick={() => { setA({ mode: 'name', name: x }); setB({ mode: 'name', name: y }); setPrep(''); start(() => startCompareCompanies({ name: x }, { name: y })); }}>{x} vs {y}</button>)}</div>
    {prep && <CardError reason={prep}/>}
    {job?.stored && <div className="pg-stored" role="status">Saved result from {when(job.created_at)}.
      <button type="button" className="pg-btn ghost small" onClick={() => refreshStored({ id: job.history_id })}>Refresh with latest data</button></div>}
    {error && <CardError reason={error} onRetry={retry}/>}
    {job?.status !== 'completed' && <WorkingStatus job={job} busy={busy} onStop={stop} expected={25}/>}
    {errors.scorecard && <CardError reason={errors.scorecard}/>}
    {(busy || job) && !whatChanged && <>
      {sc ? <Card className="pg-verdict"><StreamText text={sc.verdict} className="pg-verdict-text"/>
        <div className="pg-wins"><span className="a">{names.a}: {sc.wins.a} wins</span><span className="b">{names.b}: {sc.wins.b} wins</span></div></Card>
        : busy && <Skeleton rows={2}/>}
      <div className="pg-two">
        {sc ? <Card title="Scorecard" meta="0–100, method below">
          <ResponsiveContainer width="100%" height={260}><RadarChart data={sc.radar.map(r => ({ ...r, a: r.a ?? 0, b: r.b ?? 0 }))} outerRadius="72%">
            <PolarGrid stroke="var(--a-grid)"/><PolarAngleAxis dataKey="axis" tick={{ fill: 'var(--a-soft)', fontSize: 12 }}/>
            <PolarRadiusAxis domain={[0, 100]} tick={false} axisLine={false}/>
            <Radar name={names.a} dataKey="a" stroke={A_COLOR} fill={A_COLOR} fillOpacity={0.25}/>
            <Radar name={names.b} dataKey="b" stroke={B_COLOR} fill={B_COLOR} fillOpacity={0.18} strokeDasharray="5 3"/>
            <Legend/><Tooltip contentStyle={tip}/></RadarChart></ResponsiveContainer>
          <details className="pg-method"><summary>How the scores are worked out</summary><ul>{Object.entries(sc.method).map(([k, v]) => <li key={k}><b>{k}</b>: {v}</li>)}</ul>
            <p className="pg-note">A blank axis means that number is not available (for banks, debt/equity is not used).</p></details>
        </Card> : busy && <Skeleton kind="chart"/>}
        {sc ? <Card title="Face-off" meta="8 numbers · ticks mark the better one"><FaceOff rows={sc.face_off} names={names}/></Card> : busy && <Skeleton rows={8}/>}
      </div>
      <div className="pg-grid3">
        {sections.charts ? <>
          <ChartCard title="Revenue, last 5 years" chart={sections.charts.revenue} names={names} kind="bar" unit={sections.charts.revenue.unit}/>
          <ChartCard title="Operating margin" chart={sections.charts.margin} names={names} unit="%"/>
          <ChartCard title="Share price, 1 year" chart={sections.charts.price} names={names} xKey="date" unit="rebased to 100"/>
        </> : busy && [0, 1, 2].map(i => <Skeleton key={i} kind="chart"/>)}
      </div>
      {sections.strengths_risks ? <div className="pg-grid2">{['a', 'b'].map(side => { const s = sections.strengths_risks[side]; return <Card key={side} title={s.name} className={`pg-side-${side}`}>
        <h3 className="pg-sub">Strengths</h3>{s.strengths.length ? <ul className="pg-list good">{s.strengths.map((x, i) => <li key={i}>{x.text} <SourceChip source={x.source} onOpen={onOpenSource}/></li>)}</ul> : <p className="pg-note">None stood out on these numbers.</p>}
        <h3 className="pg-sub">Risks</h3>{s.risks.length ? <ul className="pg-list bad">{s.risks.map((x, i) => <li key={i}>{x.text} <SourceChip source={x.source} onOpen={onOpenSource}/></li>)}</ul> : <p className="pg-note">None stood out on these numbers.</p>}
      </Card>; })}</div> : busy && <div className="pg-grid2"><Skeleton rows={5}/><Skeleton rows={5}/></div>}
      {sections.news?.items?.length > 0 && <Card title="This week's news" meta="dated, original publishers"><ul className="pg-list">{sections.news.items.map(n => <li key={n.url}>
        <a href={n.url} target="_blank" rel="noreferrer">{n.headline}</a> <span className="pg-meta">{n.date || ''}{n.publisher ? ` · ${n.publisher}` : ''}</span></li>)}</ul></Card>}
      {errors.news && <CardError reason={errors.news}/>}
    </>}
    {whatChanged && (sections.what_changed ? <WhatChanged data={sections.what_changed} onOpen={onOpenSource}/> : errors.what_changed ? <CardError reason={errors.what_changed} onRetry={retry}/> : <Skeleton rows={4}/>)}
    {sections.critic && <p className="pg-critic"><Check size={14} aria-hidden="true"/> {sections.critic.note}</p>}
    {done && !whatChanged && <AskAboutThis jobId={job?.stored ? null : job?.job_id} historyId={job?.history_id} label="this comparison"
      pinDocumentId={sections.inputs?.a?.input?.document_id || sections.inputs?.a?.document_id || null}
      examples={['Show margins as a chart', 'Which has the stronger balance sheet?', 'Why did one grow faster?']}/>}
    {done && <Card title="Next">
      <div className="pg-chips">{(sections.followups || []).map(q => <button key={q} type="button" className="pg-chip" onClick={() => onAsk(q)}><MessageSquarePlus size={14}/> {q}</button>)}</div>
      <div className="pg-actions">
        {sections.board_request && <button type="button" className="pg-btn" onClick={() => onBoard(sections.board_request.text)}><Workflow size={15}/> Send both to the Investment Board</button>}
        <button type="button" className="pg-btn" onClick={() => window.print()}><FileDown size={15}/> Download PDF</button>
      </div>
    </Card>}
    {job?.agents?.length > 0 && <AgentsLine done={done} agents={job.agents} seconds={job.elapsed_s} steps={job.steps || []}/>}
    {done && <p className="pg-note">Public filings data and prices are delayed provider values; report figures carry their page. A research view, not a buy or sell recommendation.</p>}
    </SplitLayout>
  </div>;
}
