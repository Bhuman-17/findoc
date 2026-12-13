import { useMemo, useState } from 'react';
import { Area, AreaChart, Bar, BarChart, CartesianGrid, Cell, Line, LineChart, ReferenceLine, ResponsiveContainer, Scatter, ScatterChart,
  Tooltip, XAxis, YAxis, ZAxis, LabelList } from 'recharts';
import { AGENT_NAMES, WAVES, agentState, elapsedLabel, inr, lakh, ratingClass, rebasedSeries, understoodChips } from './boardV2Data.mjs';
import './boardV2.css';
import { AgentsLine, PageChip, Reveal, useChartAnim } from '../v1/V1Parts.jsx';

// Investment Board v2 (design canvas "Investment Board", artboards 1 and 2).
// 1 = while working: "Understood as" chips, agents grouped by wave with live status, early KPI cards, Pause/Stop.
// 2 = the memo: answer, mix donut, KPIs, outcome range, scorecard, four charts, why/risks/what would change,
//     news, report facts, who worked on it, sources and limits, ask next.
const MIX_COLOURS = ['#60A5FA', '#2DD4BF', '#FBBF24', '#C084FC', '#F472B6', '#64748B'];
const LINE_COLOURS = ['#60A5FA', '#2DD4BF', '#FBBF24', '#C084FC', '#F472B6'];
const tip = { background: 'var(--b2-panel)', border: '1px solid var(--b2-line)', borderRadius: 10, color: 'var(--b2-text)', fontSize: 12 };

export default function BoardV2({ run, onPause, onStop, onAskNext, onChangeInputs, onDownload, busy }) {
  const state = run?.state || {};
  const memo = state.memo;
  const active = ['queued', 'running', 'correcting'].includes(run?.status);
  return <div className="b2" data-status={run?.status}>
    {(!memo || active) && <Working run={run} state={state} onPause={onPause} onStop={onStop} busy={busy}/>}
    {memo && !active && <Memo run={run} memo={memo} state={state} onAskNext={onAskNext} onChangeInputs={onChangeInputs} onDownload={onDownload}/>}
    {run?.status === 'failed' && <p className="b2-alert" role="alert">{state.error || 'The run stopped. Start it again to retry.'}</p>}
  </div>;
}

function Working({ run, state, onPause, onStop, busy }) {
  const plan = state.plan;
  const chips = understoodChips(plan?.understood, run?.request);
  const progress = state.progress || {};
  const started = state.started ? Math.max(0, Date.now() / 1000 - state.started) : 0;
  const done = Object.values(progress).filter(p => ['done', 'limited', 'skipped', 'failed'].includes(p.status)).length;
  const total = Math.max(1, (plan?.agents || []).length);
  const kpis = state.findings?.market?.data?.kpis || [];
  const news = state.findings?.research?.data?.news || [];
  return <section className="b2-card" aria-label="The team is working">
    <div className="b2-row b2-between">
      <h2>{run?.status === 'queued' ? (run?.queue?.text || 'Starting…') : `The team is working · ${elapsedLabel(started)}`}</h2>
      <div className="b2-row">
        <button type="button" className="b2-btn" disabled={busy} onClick={onPause}>Pause</button>
        <button type="button" className="b2-btn" disabled={busy} onClick={onStop}>{run?.status === 'queued' && run?.queue ? 'Cancel' : 'Stop'}</button>
      </div>
    </div>
    {chips.length > 0 && <div className="b2-chips" aria-label="Understood as"><span className="b2-muted">Understood as:</span>{chips.map(c => <span className="b2-chip" key={c}>{c}</span>)}</div>}
    <div className="b2-bar" role="progressbar" aria-valuemin={0} aria-valuemax={100} aria-valuenow={Math.round(done / total * 100)}><i style={{ width: `${Math.min(100, done / total * 100)}%` }}/></div>
    {plan ? WAVES.map(w => {
      const wave = plan.waves.find(x => x.id === w.id);
      const names = w.id === 'plan' ? ['manager'] : [...(wave?.agents || []), ...plan.not_needed.filter(a => w.optional.includes(a))];
      if (!names.length) return null;
      return <div key={w.id} className="b2-wave">
        <p className="b2-wave-title">{w.title}</p>
        <div className="b2-agents">{names.map(a => {
          const s = agentState(a, progress, plan, run?.status);
          return <div key={a} className={`b2-agent ${s.cls}`}><span className="b2-dot" aria-hidden="true"/>{a === 'manager' && w.id === 'plan' ? plan.picked : AGENT_NAMES[a]}<span className="b2-st">{s.label}</span></div>;
        })}</div>
      </div>;
    }) : <p className="b2-muted">The Portfolio Manager is planning…</p>}
    {(kpis.length > 0 || news.length > 0) && <div className="b2-early">
      <div className="b2-row b2-between"><h3>First results</h3><span className="b2-muted">Cards appear as each agent finishes</span></div>
      <div className="b2-kpis">{kpis.map(k => <Kpi key={k.label} k={k}/>)}{news.length > 0 && <Kpi k={{ label: 'News found', value: `${news.length} articles`, sub: 'dated, trusted publishers' }}/>}</div>
    </div>}
    <p className="b2-muted">Nothing blocks the run: if a source is missing, the memo says so in its limits instead of asking you to choose.</p>
  </section>;
}

function Kpi({ k }) {
  return <div className="b2-kpi"><span className="b2-kl">{k.label}</span><span className="b2-kv">{k.value}</span>{k.sub && <span className="b2-ks">{k.sub}</span>}</div>;
}

function Donut({ mix, amount }) {
  const r = 60, c = 2 * Math.PI * r;
  let offset = 0;
  return <svg width="180" height="180" viewBox="0 0 180 180" role="img" aria-label={`Suggested mix: ${mix.map(m => `${m.label} ${m.pct.toFixed(0)}%`).join(', ')}`}>
    {mix.map((m, i) => { const len = c * m.pct / 100; const el = <circle key={m.symbol} cx="90" cy="90" r={r} fill="none" stroke={MIX_COLOURS[i % MIX_COLOURS.length]} strokeWidth="24"
      strokeDasharray={`${len} ${c - len}`} strokeDashoffset={-offset} transform="rotate(-90 90 90)"/>; offset += len; return el; })}
    <text x="90" y="86" textAnchor="middle" className="b2-donut-big">{amount ? lakh(amount) : '100%'}</text>
    <text x="90" y="106" textAnchor="middle" className="b2-donut-small">suggested mix</text>
  </svg>;
}

function ChartCard({ note, children, extra }) {
  return <section className="b2-card" aria-label={note?.title}>
    <div className="b2-row b2-between"><h2>{note?.title}</h2>{extra}</div>
    <p className="b2-muted">{note?.unit}</p>
    {children}
    {note?.takeaway && <p className="b2-take">Takeaway: {note.takeaway}</p>}
    <p className="b2-src">Source: {note?.source}</p>
  </section>;
}

function keyNumbers(memo) {
  // The design's four numbers, from the memo's own figures; falls back to the memo KPIs when there is no mix outcome.
  const o = memo.outcome_range;
  const checks = memo.checks || [];
  const out = [];
  if (o?.past_yearly_return_pct != null) out.push({ label: 'Past yearly return', value: `${o.past_yearly_return_pct.toFixed(1)}%`, sub: 'of this mix · not a promise' });
  if (o?.worst_past_fall_pct != null) out.push({ label: 'Worst past fall', value: `${Number(o.worst_past_fall_pct).toFixed(1)}%`, sub: 'peak to bottom', tone: 'b2-neg' });
  if (checks.length) out.push({ label: 'Policy checks', value: `${checks.filter(c => c.passed).length}/${checks.length}`, sub: 'passed', tone: checks.every(c => c.passed) ? 'b2-pos' : '' });
  if (o?.typical != null) out.push({ label: `Value after ${o.years} yrs`, value: lakh(o.typical), sub: 'middle case' });
  for (const k of memo.kpis || []) if (out.length < 4 && !out.some(x => x.label === k.label)) out.push(k);
  return out.slice(0, 4);
}

function Memo({ run, memo, state, onAskNext, onChangeInputs, onDownload }) {
  const [range, setRange] = useState('5Y');
  const names = useMemo(() => Object.fromEntries((memo.scorecard || []).map(r => [r.symbol, r.company])), [memo]);
  const rebased = rebasedSeries(memo.charts?.price_rebased?.[range] || []);
  const symbols = Object.keys((memo.charts?.price_rebased?.[range] || [])[0] || {}).filter(k => k !== 'date');
  const o = memo.outcome_range;
  const elapsed = state.elapsed_session_seconds;
  const notes = memo.chart_notes || {};
  const findings = state.findings || {};
  const anim = useChartAnim();
  const said = (memo.agents_used || []).filter(a => findings[a.id]?.summary);
  const hasWhy = (memo.mix || []).some(m => m.why);
  const when = run?.updated_at || run?.created_at;
  return <>
    <section className="b2-card v1-card v1-accent b2v1-memo" aria-label="Board memo">
      <div className="b2-row b2-between">
        <p className="v1-label">Board memo{memo.title ? ` · ${memo.title}` : ''}</p>
        <span className="b2-muted">{when ? new Date(when).toLocaleDateString('en-IN', { day: 'numeric', month: 'short' }) : ''}{elapsed ? ` · ${elapsedLabel(elapsed)}` : ''} · {state.critique?.approved === false ? 'corrected by the Critic' : 'checked by the Critic'}</span>
      </div>
      {memo.view_label && <span className="b2-chip b2-chip-teal">FinDoc research view · {memo.view_label}</span>}
      <p className="b2v1-verdict">{memo.answer}</p>
      <div className="v1-kpis">{keyNumbers(memo).map((k, i) => <Reveal key={k.label} index={i} className="v1-kpi"><span>{k.label}</span><strong className={k.tone || ''}>{k.value}</strong>{k.sub && <small>{k.sub}</small>}</Reveal>)}</div>
    </section>

    {memo.mix?.length > 0 && <section className="b2-card v1-card b2v1-mix" aria-label="Plan mix">
      <Donut mix={memo.mix} amount={o?.amount}/>
      <div className="b2-table-wrap"><table className="v1-table"><thead><tr><th scope="col">Where</th><th scope="col">Share</th><th scope="col">Amount</th>{hasWhy && <th scope="col">Why</th>}</tr></thead>
        <tbody>{memo.mix.map((m, i) => <tr key={m.symbol}><td><i className="b2v1-swatch" style={{ background: MIX_COLOURS[i % MIX_COLOURS.length] }}/>{m.label}</td>
          <td>{m.pct.toFixed(1)}%</td><td>{m.inr != null ? inr(m.inr) : '—'}</td>{hasWhy && <td>{m.why || ''}</td>}</tr>)}</tbody></table></div>
    </section>}

    {(memo.risks?.length > 0 || memo.would_change?.length > 0) && <div className="b2-grid2">
      <ListCard title="Risks to watch" items={memo.risks}/>
      <ListCard title={memo.next_steps?.length ? 'Next steps' : 'What would change the view'} items={memo.next_steps?.length ? memo.next_steps : memo.would_change}/>
    </div>}

    {o && <section className="b2-card" aria-label="Outcome range">
      <h2>What could {lakh(o.amount)} become in {o.years} years?</h2>
      <p className="b2-muted">If the next {o.years} years behave like the past for this mix. Not a forecast.</p>
      <OutcomeBar o={o}/>
      <div className="b2-three">
        <div><span className="b2-kl">Bad case</span><div className="b2-kv b2-neg">{lakh(o.bad)}</div></div>
        <div><span className="b2-kl">Typical</span><div className="b2-kv">{lakh(o.typical)}</div></div>
        <div><span className="b2-kl">Good case</span><div className="b2-kv b2-pos">{lakh(o.good)}</div></div>
      </div>
      <details className="b2-how"><summary>How this is calculated</summary><p>{o.method}</p></details>
    </section>}

    {memo.funds?.length > 0 && <section className="b2-card" aria-label="Funds"><h2>Funds you named</h2>
      <div className="b2-table-wrap"><table className="b2-table"><thead><tr><th scope="col">Scheme</th><th scope="col">NAV</th><th scope="col">1 year</th><th scope="col">3 years (a year)</th><th scope="col">5 years (a year)</th><th scope="col">SIP illustration</th></tr></thead>
        <tbody>{memo.funds.map(f => <tr key={f.scheme}><td><strong>{f.scheme}</strong><span className="b2-num">{f.category}</span></td><td>₹{Number(f.nav).toLocaleString('en-IN')}<span className="b2-num">{f.nav_date}</span></td>
          {['1y', '3y', '5y'].map(k => <td key={k}>{f.returns?.[k] ? `${f.returns[k].value_pct.toFixed(2)}%` : '—'}</td>)}
          <td>{f.sip_illustration ? <>{inr(f.sip_illustration.value)}<span className="b2-num">{inr(f.sip_illustration.monthly)} a month at {f.sip_illustration.rate_pct}%</span></> : '—'}</td></tr>)}</tbody></table></div>
      <p className="b2-src">Source: AMFI official NAV · point-to-point returns, before exit loads and taxes · past performance only</p>
    </section>}

    {memo.scorecard?.length > 0 && <section className="b2-card" aria-label="Scorecard">
      <div className="b2-row b2-between"><h2>Scorecard</h2><span className="b2-muted">Strong / Fair / Weak · the number behind each rating</span></div>
      <div className="b2-table-wrap"><table className="b2-table"><thead><tr><th scope="col">Company</th>{['Growth', 'Profitability', 'Valuation', 'Momentum', 'Risk'].map(h => <th scope="col" key={h}>{h}</th>)}</tr></thead>
        <tbody>{memo.scorecard.map(r => <tr key={r.symbol}><td><strong>{r.company}</strong></td>{['growth', 'profitability', 'valuation', 'momentum', 'risk'].map(k => {
          const c = r.cells[k]; return <td key={k} title={c.source}><span className={`b2-pill ${ratingClass(c.rating)}`}>{c.rating}</span><span className="b2-num">{c.number}</span></td>; })}</tr>)}</tbody></table></div>
      <details className="b2-how"><summary>How ratings are set</summary><ul>{Object.values(memo.rating_rules || {}).map(t => <li key={t}>{t}</li>)}</ul></details>
    </section>}

    <div className="b2-grid2">
      {rebased.length > 1 && <ChartCard note={notes.price_rebased} extra={<div className="b2-seg" role="group" aria-label="Chart range">{['1Y', '3Y', '5Y'].map(w =>
        <button type="button" key={w} className={w === range ? 'on' : ''} aria-pressed={w === range} onClick={() => setRange(w)}>{w}</button>)}</div>}>
        <div className="b2-chart"><ResponsiveContainer width="100%" height={230}><LineChart data={rebased} margin={{ top: 8, right: 8, left: -12, bottom: 0 }}>
          <CartesianGrid stroke="var(--b2-grid)" strokeDasharray="3 4" vertical={false}/>
          <XAxis dataKey="date" tick={{ fill: 'var(--b2-faint)', fontSize: 11 }} minTickGap={40} tickFormatter={d => d.slice(0, 7)}/>
          <YAxis tick={{ fill: 'var(--b2-faint)', fontSize: 11 }} domain={['auto', 'auto']}/>
          <ReferenceLine y={100} stroke="var(--b2-faint)" strokeDasharray="4 4"/>
          <Tooltip contentStyle={tip}/>
          {symbols.map((s, i) => <Line {...anim(rebased.length * symbols.length)} key={s} dataKey={s} name={names[s] || s} dot={false} stroke={LINE_COLOURS[i % LINE_COLOURS.length]} strokeWidth={2.2} strokeDasharray={i === 2 ? '6 4' : undefined}/>)}
        </LineChart></ResponsiveContainer></div>
        <div className="b2-legend-row">{symbols.map((s, i) => <span key={s} style={{ color: LINE_COLOURS[i % LINE_COLOURS.length] }}>━ {names[s] || s}</span>)}</div>
      </ChartCard>}
      {memo.charts?.risk_return?.length > 1 && <ChartCard note={notes.risk_return}>
        <div className="b2-chart"><ResponsiveContainer width="100%" height={230}><ScatterChart margin={{ top: 12, right: 24, left: -8, bottom: 8 }}>
          <CartesianGrid stroke="var(--b2-grid)" strokeDasharray="3 4"/>
          <XAxis type="number" dataKey="volatility_pct" name="Yearly swings" unit="%" tick={{ fill: 'var(--b2-faint)', fontSize: 11 }} domain={[0, 'auto']}/>
          <YAxis type="number" dataKey="annual_return_pct" name="Past yearly return" unit="%" tick={{ fill: 'var(--b2-faint)', fontSize: 11 }}/>
          <ZAxis range={[120, 120]}/><ReferenceLine y={0} stroke="var(--b2-faint)"/>
          <Tooltip contentStyle={tip} formatter={v => `${Number(v).toFixed(1)}%`} labelFormatter={() => ''}/>
          <Scatter data={memo.charts.risk_return}>
            {memo.charts.risk_return.map((p, i) => <Cell key={p.symbol} fill={p.mix ? 'var(--b2-text)' : LINE_COLOURS[i % LINE_COLOURS.length]}/>)}
            <LabelList dataKey="label" position="right" style={{ fill: 'var(--b2-text)', fontSize: 11 }}/>
          </Scatter>
        </ScatterChart></ResponsiveContainer></div>
      </ChartCard>}
      {memo.charts?.drawdown?.length > 2 && <ChartCard note={notes.drawdown}>
        <div className="b2-chart"><ResponsiveContainer width="100%" height={200}><AreaChart data={memo.charts.drawdown} margin={{ top: 8, right: 8, left: -12, bottom: 0 }}>
          <CartesianGrid stroke="var(--b2-grid)" strokeDasharray="3 4" vertical={false}/>
          <XAxis dataKey="date" tick={{ fill: 'var(--b2-faint)', fontSize: 11 }} minTickGap={40} tickFormatter={d => d.slice(0, 7)}/>
          <YAxis tick={{ fill: 'var(--b2-faint)', fontSize: 11 }} domain={['auto', 0]} unit="%"/>
          <Tooltip contentStyle={tip} formatter={v => `${Number(v).toFixed(1)}%`}/>
          <Area {...anim(memo.charts.drawdown.length)} dataKey="value" name="Below previous high" stroke="var(--b2-neg)" fill="var(--b2-neg-soft)" strokeWidth={1.8}/>
        </AreaChart></ResponsiveContainer></div>
      </ChartCard>}
      {memo.charts?.growth_bars?.length > 0 && <ChartCard note={notes.growth_bars}>
        <div className="b2-chart"><ResponsiveContainer width="100%" height={200}><BarChart data={memo.charts.growth_bars} margin={{ top: 16, right: 8, left: -12, bottom: 0 }}>
          <CartesianGrid stroke="var(--b2-grid)" strokeDasharray="3 4" vertical={false}/>
          <XAxis dataKey="company" tick={{ fill: 'var(--b2-faint)', fontSize: 11 }} interval={0}/>
          <YAxis tick={{ fill: 'var(--b2-faint)', fontSize: 11 }} unit="%" domain={[dataMin => Math.min(0, dataMin), 'auto']}/>
          <ReferenceLine y={0} stroke="var(--b2-faint)"/>
          <Tooltip contentStyle={tip} formatter={v => `${Number(v).toFixed(1)}% a year`}/>
          <Bar dataKey="revenue_cagr_pct" name="Revenue growth" radius={[5, 5, 0, 0]}>
            {memo.charts.growth_bars.map(g => <Cell key={g.company} fill={g.revenue_cagr_pct < 0 ? 'var(--b2-neg)' : '#60A5FA'}/>)}
            <LabelList dataKey="revenue_cagr_pct" position="top" formatter={v => `${Number(v).toFixed(1)}%`} style={{ fill: 'var(--b2-text)', fontSize: 11 }}/>
          </Bar>
        </BarChart></ResponsiveContainer></div>
      </ChartCard>}
    </div>

    {memo.why?.length > 0 && <ListCard title="Why this view" items={memo.why}/>}

    {memo.checks?.length > 0 && <section className="b2-card" aria-label="Policy checks"><h2>Checks</h2>
      <ul className="b2-checks">{memo.checks.map((c, i) => <li key={`${i}-${c.rule}`} className={c.passed ? 'ok' : 'flag'}><strong>{c.passed ? 'Passed' : 'Flag'}</strong> {c.rule} — {c.value}{c.detail ? `. ${c.detail}` : ''}</li>)}</ul>
    </section>}

    {memo.news?.length > 0 && <section className="b2-card" aria-label="News"><h2>News that matters</h2>
      {memo.news.map((n, i) => <div className="b2-news" key={`${i}-${n.url}`}><span className="b2-date">{n.date || 'undated'}</span>
        <div className="b2-news-body"><strong>{n.headline}</strong>{n.why_it_matters && <p className="b2-muted">Why it matters: {n.why_it_matters}</p>}</div>
        <a className="b2-chip" href={n.url} target="_blank" rel="noreferrer">{n.publisher || 'Source'}</a></div>)}
    </section>}

    {memo.report_facts?.length > 0 && <section className="b2-card" aria-label="From your report"><h2>From your report · {memo.report_facts[0].document}</h2>
      <ul className="b2-list">{memo.report_facts.map((f, i) => <li key={i}>{f.text} <PageChip page={f.page}/></li>)}</ul></section>}

    {said.length > 0 && <section className="b2-card v1-card" aria-label="What each agent said">
      <div className="b2-row b2-between"><h2>What each agent said</h2><span className="b2-muted">tap to open</span></div>
      <div className="b2v1-said">{said.map(a => <details key={a.id}>
        <summary><strong>{a.name}</strong> · <span>{findings[a.id].summary.length > 90 ? `${findings[a.id].summary.slice(0, 88)}…` : findings[a.id].summary}</span></summary>
        <p>{findings[a.id].summary}</p>
        {findings[a.id].highlights?.length > 0 && <ul className="b2-list">{findings[a.id].highlights.map((h, i) => <li key={i}>{typeof h === 'string' ? h : h.text || JSON.stringify(h)}</li>)}</ul>}
      </details>)}</div>
    </section>}

    <AgentsLine done agents={(memo.agents_used || []).map(a => a.name)} seconds={elapsed}
      extra={memo.skills_used?.length ? `${memo.skills_used.length} skills used` : ''}
      steps={(memo.agents_used || []).filter(a => findings[a.id]).map(a => ({ agent_name: a.name, text: findings[a.id].status === 'done' ? 'finished' : findings[a.id].status }))}/>

    <div className="b2-row b2v1-actions">
      <button type="button" className="v1-btn" onClick={onChangeInputs}>Ask a follow-up</button>
      <button type="button" className="v1-btn" onClick={onDownload}>Download PDF</button>
      <span className="b2-muted">Research view, not a buy or sell order.</span>
    </div>

    <details className="b2-card"><summary>Sources and limits</summary>
      <ul className="b2-list">{(memo.sources || []).map((s, i) => <li key={i}>{s.url ? <a href={s.url} target="_blank" rel="noreferrer">{s.title}</a> : s.title}{s.as_of ? ` · ${s.as_of}` : ''} <span className="b2-muted">({s.agent})</span></li>)}</ul>
      {memo.limits?.length > 0 && <><h3>Limits</h3><ul className="b2-list">{memo.limits.map((l, i) => <li key={`${i}-${l}`}>{l}</li>)}</ul></>}
      {memo.verification && <p className="b2-muted">{memo.verification.method}</p>}
    </details>

    {memo.ask_next?.length > 0 && <section className="b2-card" aria-label="Ask next"><h2>Ask next</h2>
      <div className="b2-chips">{memo.ask_next.map((q, i) => <button type="button" className="b2-chip b2-chip-btn" key={`${i}-${q}`} onClick={() => onAskNext?.(q)}>{q}</button>)}</div></section>}
    <p className="b2-muted b2-disclaimer">{memo.disclaimer}</p>
  </>;
}

function ListCard({ title, items }) {
  if (!items?.length) return null;
  return <section className="b2-card"><h2>{title}</h2><ul className="b2-list">{items.map((t, i) => <li key={`${i}-${t}`}>{t}</li>)}</ul></section>;
}

function OutcomeBar({ o }) {
  const lo = Math.min(o.bad, o.amount) * 0.95, hi = Math.max(o.good, o.amount) * 1.05;
  const x = v => 40 + (v - lo) / (hi - lo) * 920;
  return <svg width="100%" height="96" viewBox="0 0 1000 96" preserveAspectRatio="none" role="img"
    aria-label={`Range: bad ${lakh(o.bad)}, typical ${lakh(o.typical)}, good ${lakh(o.good)}; you put in ${lakh(o.amount)}`}>
    <rect x="40" y="38" width="920" height="16" rx="8" className="b2-range-track"/>
    <rect x={x(o.bad)} y="38" width={Math.max(4, x(o.good) - x(o.bad))} height="16" rx="8" fill="#2F6FEB"/>
    <line x1={x(o.amount)} y1="20" x2={x(o.amount)} y2="72" className="b2-range-amount" strokeWidth="2" strokeDasharray="4 3"/>
    <line x1={x(o.bad)} y1="28" x2={x(o.bad)} y2="64" stroke="var(--b2-neg)" strokeWidth="3"/>
    <line x1={x(o.typical)} y1="24" x2={x(o.typical)} y2="68" className="b2-range-mid" strokeWidth="3"/>
    <line x1={x(o.good)} y1="28" x2={x(o.good)} y2="64" stroke="var(--b2-pos)" strokeWidth="3"/>
    <text x={x(o.amount)} y="90" textAnchor="middle" className="b2-range-label">you put in {lakh(o.amount)}</text>
  </svg>;
}
