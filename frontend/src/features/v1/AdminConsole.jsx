// Admin console v1 (AdminSLO / AdminArchitecture): Overview / SLO scorecard / Architecture / Users and usage.
// Admin role only — the page is only linked for admins and every admin endpoint checks the role on the server.
// SLO numbers come only from /api/admin/slo (slo_report.json). "Unknown" is never shown as 0.
import { useEffect, useMemo, useState } from 'react';
import { downloadAdminSloPdf, getAdminSlo, getQueueState, getAdminProviderHealth, previewSloTargets, getAdminCheckpoints } from '../../services/api';
import { AgentRegistry } from '../admin/ArchitectureModal.jsx';
import ArchitectureFlow from './ArchitectureFlow.jsx';
import { CountUp, Reveal, Tabs } from './V1Parts.jsx';
import { STATUS_LABEL, filterSlos, groupBars, headline, latencyTiles, matrix, money, sloTarget, sloValue } from './adminData.mjs';

const TONE = { met: 'good', close: 'warn', missed: 'bad', not_measured: '' };
const MARK = { met: '✓', close: '~', missed: '✕', not_measured: '·' };

function Ring({ met, total }) {
  const r = 46, c = 2 * Math.PI * r, frac = total ? met / total : 0;
  return <svg className="v1-ring" width="124" height="124" viewBox="0 0 124 124" role="img" aria-label={`${met} of ${total} targets met`}>
    <circle cx="62" cy="62" r={r} fill="none" stroke="var(--pg-r-bg)" strokeWidth="10"/>
    <circle cx="62" cy="62" r={r} fill="none" stroke="var(--pg-pos)" strokeWidth="10" strokeLinecap="round" strokeDasharray={`${c * frac} ${c}`}
      transform="rotate(-90 62 62)" className="v1-ring-fill"/>
    <text x="62" y="64" textAnchor="middle" className="v1-ring-big">{met}/{total}</text>
    <text x="62" y="84" textAnchor="middle" className="v1-ring-small">targets met</text>
  </svg>;
}

// v1.1 (M-03): targets come from evaluation/slo_config.yaml; an Admin can preview a different target (nothing saved).
function TargetPreview({ slo, run }) {
  const [key, setKey] = useState('faithfulness');
  const [target, setTarget] = useState('0.9');
  const [out, setOut] = useState(null);
  const [err, setErr] = useState('');
  const row = run.slos.find(r => r.key === key);
  const go = async () => { setErr(''); try { setOut(await previewSloTargets({ [key]: Number(target) })); } catch (e) { setErr(e.message); } };
  const changed = out?.slos?.find(r => r.key === key);
  return <section className="v1-card"><h3 className="v1-card-title">SLO targets · config {slo?.config?.version || 'not loaded'}</h3>
    <p className="v1-note">Targets live in {slo?.config?.path || 'evaluation/slo_config.yaml'} ({slo?.config?.count ?? '—'} SLOs). Changing a target there flips the status here without a code change. Try a target below (preview only; recorded in the audit log, nothing is saved).</p>
    <div className="v1-row">
      <label className="v1-scope-select"><span className="v1-muted">SLO </span><select aria-label="SLO to preview" value={key} onChange={e => { setKey(e.target.value); setOut(null); }}>{run.slos.map(r => <option key={r.key} value={r.key}>{r.label}</option>)}</select></label>
      <label className="v1-scope-select"><span className="v1-muted">Target </span><input aria-label="Preview target" type="number" step="0.01" value={target} onChange={e => setTarget(e.target.value)}/></label>
      <button type="button" className="v1-btn" onClick={go}>Preview</button>
    </div>
    {row && <p className="v1-muted">Now: {sloValue(row)} against {sloTarget(row)} → {STATUS_LABEL[row.status]}</p>}
    {changed && <p role="status">Preview: {changed.label} {changed.operator} {changed.target} → <b>{STATUS_LABEL[changed.status]}</b> · {out.run.met}/{out.run.total} met</p>}
    {err && <p className="v1-note">{err}</p>}
  </section>;
}

function Scorecard({ slo }) {
  const runs = slo?.runs || [];
  const provider=slo?.provider_status;
  const [runId, setRunId] = useState(null);
  const [filter, setFilter] = useState('all');
  const run = runs.find(r => r.id === runId) || runs[0];
  const bars = useMemo(() => groupBars(run), [run]);
  const mx = useMemo(() => matrix(runs), [runs]);
  if (!run) return <section className="v1-card"><p className="v1-note">No SLO run recorded yet. Run scripts/evaluation/slo_report.py; its results appear here.</p></section>;
  const tiles = filterSlos(run, filter);
  const gaps = run.slos.filter(r => r.status === 'missed' || r.status === 'close');
  return <>
    <p role="status">AI provider: {provider?.provider || 'not reported'} / {provider?.model || 'not reported'} | {provider?.configured ? 'configured' : 'configuration unavailable'} | {provider?.total ?? 'unreported'} failed model operations since startup</p>
    <section className="v1-card v1-accent v1-slo-head">
      <Ring met={run.met} total={run.total}/>
      <div className="v1-slo-mid">
        <p className="v1-label">Service-level objectives · {run === runs[0] ? 'latest run' : 'earlier run'}</p>
        <p className="v1-takeaway">{headline(run)}</p>
        <div className="v1-row">
          <label className="v1-scope-select"><span className="v1-muted">Run </span>
            <select value={run.id} onChange={e => setRunId(e.target.value)}>{runs.map(r => <option key={r.id} value={r.id}>{r.label}</option>)}</select></label>
          <button type="button" className="v1-btn v1-primary" onClick={() => downloadAdminSloPdf().catch(e => window.alert(e.message))}>Download PDF</button>
        </div>
      </div>
      <div className="v1-slo-bars">{bars.map(b => <div key={b.group}>
        <div className="v1-row v1-between"><span>{b.group}</span><span className="v1-muted">{b.met}/{b.total}</span></div>
        <div className="v1-slo-cells">{b.cells.map((s, i) => <i key={i} className={`v1-cell ${TONE[s]}`} title={STATUS_LABEL[s]}/>)}</div>
      </div>)}</div>
    </section>
    <div className="v1-row v1-between">
      <div className="v1-row" role="group" aria-label="Filter objectives">
        {[['all', `All ${run.total}`], ['missed', `Missed ${run.slos.filter(r => r.status !== 'met').length}`], ['safety', 'Safety'], ['retrieval', 'Retrieval']].map(([k, l]) =>
          <button key={k} type="button" className="v1-chip" aria-pressed={filter === k} onClick={() => setFilter(k)}>{l}</button>)}
      </div>
      <span className="v1-muted"><i className="v1-cell good v1-key-dot"/> Met <i className="v1-cell warn v1-key-dot"/> Close (within 5 points) <i className="v1-cell bad v1-key-dot"/> Missed</span>
    </div>
    <div className="v1-slo-grid">{tiles.map((r, i) => <Reveal key={r.key} index={i} className={`v1-slo-tile ${TONE[r.status]}`}>
      <div className="v1-row v1-between"><span className="v1-muted">{String(r.number).padStart(2, '0')} · {r.area}</span><span className={`v1-pill ${TONE[r.status]}`}>{STATUS_LABEL[r.status]}</span></div>
      <strong>{r.label}</strong>
      {r.parts ? <div className="v1-slo-parts">{r.parts.map(p => <span key={p.key} className={TONE[p.status]}>{p.label}: <b>{p.actual == null ? '—' : `${p.actual.toFixed(1)} s`}</b> <small>≤ {p.target} s</small></span>)}</div>
        : <div><span className={`v1-slo-value ${TONE[r.status]}`}>{sloValue(r)}</span> <small className="v1-muted">target {sloTarget(r)}</small></div>}
      <span className="v1-muted">{r.description}</span>
      {r.justification && <details className="v1-muted"><summary>Why this target</summary>{r.justification}</details>}
    </Reveal>)}</div>
    <TargetPreview slo={slo} run={run}/>
    <div className="v1-slo-lower">
      <Reveal as="section" className="v1-card"><div className="v1-row v1-between"><h3 className="v1-card-title">Red / green matrix · last {mx.columns.length} runs</h3><span className="v1-muted">rows = objectives · columns = runs</span></div>
        <div className="v1-chart-data"><table className="v1-table v1-matrix"><thead><tr><th scope="col">Objective</th><th scope="col">Target</th>
          {mx.columns.map((c, i) => <th scope="col" key={c}>{i === mx.columns.length - 1 ? 'Latest' : c.slice(5, 10)}</th>)}</tr></thead>
          <tbody>{mx.rows.map(row => <tr key={row.key}><td>{String(row.number).padStart(2, '0')} {row.label}</td><td className="v1-muted">{row.target}</td>
            {row.cells.map((s, i) => <td key={i}><span className={`v1-mcell ${TONE[s]}`} title={STATUS_LABEL[s]} style={{ '--v1-delay': `${(row.number * 25) + i * 60}ms` }}>{MARK[s]}<span className="sr-only">{STATUS_LABEL[s]}</span></span></td>)}</tr>)}</tbody></table></div>
      </Reveal>
      <div className="v1-split-main">
        <section className="v1-card"><h3 className="v1-card-title">What is missing and the planned fix</h3>
          {gaps.length ? <table className="v1-table"><thead><tr><th scope="col">Objective</th><th scope="col">Now</th><th scope="col">Target</th><th scope="col">Fix</th></tr></thead>
            <tbody>{gaps.map(r => <tr key={r.key}><td>{r.label}</td><td className={TONE[r.status] === 'bad' ? 'v1-down' : ''}>{sloValue(r)}</td><td>{sloTarget(r)}</td><td>{r.fix}</td></tr>)}</tbody></table>
            : <p className="v1-note">Every target is met in this run.</p>}
        </section>
        <section className="v1-card"><h3 className="v1-card-title">How these are measured</h3>
          <ul className="v1-points"><li>Golden set of 50 questions across every tab, plus the capstone set of 50 labelled cases (offline, no model calls).</li>
            <li>Retrieval scores (faithfulness, precision, recall, relevance) from a live judge over policy and hybrid questions; judge confidence from the same judge.</li>
            <li>Safety rows from the policy tests, the cross-user RBAC / row-level-security tests and the attack set.</li>
            <li>Latency from the live chat gold set: time to first text (median), fast and research answers (p95).</li></ul>
          <p className="v1-note">Source: slo_report.json, written by scripts/evaluation/slo_report.py.</p></section>
      </div>
    </div>
  </>;
}

function Overview({ adminSummary, operations, slo, health, handoffs, documents = [], providerHealth }) {
  const run = slo?.runs?.[0];
  const installed = adminSummary?.admin_totals_installed;
  const routing = run?.slos?.find(r => r.key === 'query_routing_accuracy');
  const rate = operations?.cost?.usd_inr;
  const today = money(operations?.cost?.today?.usd, rate);
  const routes = Object.entries(operations?.routes || {}).sort((a, b) => b[1] - a[1]);
  const totalRoutes = routes.reduce((a, [, v]) => a + v, 0);
  const openReviews = (handoffs || []).filter(x => x.status !== 'resolved').length;
  return <>
    {installed === false && <section className="v1-card v1-notice" role="status"><strong>Admin totals need neon_admin_totals.sql</strong>
      <p className="v1-note">Until the owner runs docs/sql/neon_admin_totals.sql in Neon, totals across all users are unknown; the figures below cover only your own rows and are labelled so.</p></section>}
    <div className="v1-kpis">
      <div className="v1-kpi"><span>Model provider errors</span><strong>{providerHealth?.total ?? '—'}</strong><small>{providerHealth?.scope || 'Not available'} · refreshes every 30 seconds</small></div>
      {[['Questions answered', installed ? adminSummary?.queries : null, installed ? 'all users' : 'needs admin totals'],
        ['Documents', installed ? adminSummary?.documents : null, installed ? 'all users' : 'needs admin totals'],
        ['Open reviews', installed ? adminSummary?.open_handoffs : openReviews, installed ? 'all users' : 'yours'],
        ['Model cost · today', null, today.secondary ? `${today.secondary} at ${rate}` : 'USD; ₹ shown when a rate is available', today.primary]].map(([l, v, sub, text], i) =>
        <Reveal key={l} index={i} className="v1-kpi"><span>{l}</span><strong>{text ?? (v == null ? '—' : <CountUp value={Number(v)} format={x => Math.round(x).toLocaleString('en-IN')}/>)}</strong><small>{sub}</small></Reveal>)}
    </div>
    <section className="v1-card"><div className="v1-row v1-between"><h3 className="v1-card-title">Latency SLOs</h3><span className="v1-muted">{run ? run.label : 'no SLO run yet'}</span></div>
      <div className="v1-kpis v1-kpis-3">{latencyTiles(run).map(t => <div key={t.label} className="v1-kpi"><span>{t.label}</span><strong className={TONE[t.status] === 'bad' ? 'v1-down' : TONE[t.status] === 'good' ? 'v1-up' : ''}>{t.value}</strong><small>target {t.target} · {STATUS_LABEL[t.status]}</small></div>)}</div>
    </section>
    <div className="v1-grid2">
      <Reveal as="section" className="v1-card"><div className="v1-row v1-between"><h3 className="v1-card-title">Routing distribution</h3><span className="v1-muted">{operations?.scope === 'all_users' ? 'all users' : 'your own rows'} · last {operations?.queries ?? 0} answers</span></div>
        {routes.length ? <ul className="v1-bars">{routes.map(([k, v]) => <li key={k}><span>{k}</span><span className="v1-bar"><i style={{ width: `${(v / totalRoutes) * 100}%` }}/></span><b>{v}</b></li>)}</ul>
          : <p className="v1-note">No answers recorded yet.</p>}</Reveal>
      <section className="v1-card"><h3 className="v1-card-title">Evaluation</h3>
        <ul className="v1-bars"><li><span>Routing accuracy</span><b>{routing?.actual != null ? sloValue(routing) : '—'}</b><small className="v1-muted">target {routing ? sloTarget(routing) : '—'}</small></li>
          <li><span>SLOs met</span><b>{run ? `${run.met}/${run.total}` : '—'}</b><small className="v1-muted">{run?.generated_at?.slice(0, 10) || ''}</small></li>
          <li><span>Langfuse</span><b>{health?.langfuse_initialised ? 'Linked' : health?.langfuse ? 'Configured' : 'Check'}</b></li></ul>
        <p className="v1-note">Routing accuracy comes from the latest SLO run (slo_report.json) only.</p></section>
    </div>
    <section className="v1-card"><div className="v1-row v1-between"><h3 className="v1-card-title">Document reading</h3><span className="v1-muted">how each upload was read · parser, tables, chart images</span></div>
      {documents.some(d => d.parse) ? <div className="v1-chart-data"><table className="v1-table"><thead><tr><th scope="col">Document</th><th scope="col">Parser</th>
        <th scope="col" className="r">Tables</th><th scope="col" className="r">Charts read</th><th scope="col" className="r">OCR pages</th><th scope="col">Fallback reason</th></tr></thead>
        <tbody>{documents.filter(d => d.parse).slice(0, 20).map(d => <tr key={d.document_id}><td>{d.display_name}</td>
          <td><span className={`v1-pill ${d.parse.fallback ? 'warn' : 'good'}`}>{d.parse.parser}</span></td>
          <td className="r">{d.parse.tables_found ?? '—'}</td><td className="r">{d.parse.image_charts_read ?? 0}</td><td className="r">{d.parse.ocr_pages?.length ?? 0}</td>
          <td className="v1-muted">{d.parse.fallback_reason || '—'}</td></tr>)}</tbody></table></div>
        : <p className="v1-note">No upload has a parse record yet; documents read before 15 Nov 2026 (and the built-in policies) show "unknown". The next upload records its parser here.</p>}
    </section>
    <AgentRegistry/>
  </>;
}

function Usage({ operations }) {
  const cost = operations?.cost;
  if (!cost) return <section className="v1-card"><p className="v1-note">No usage recorded yet.</p></section>;
  const rate = cost.usd_inr;
  const total = money(cost.usd, rate), today = money(cost.today?.usd, rate);
  return <>
    <div className="v1-kpis v1-kpis-3">
      <div className="v1-kpi"><span>Model cost · today</span><strong>{today.primary}</strong><small>{today.secondary || 'USD (no USD→INR rate yet)'} · {Number(cost.today?.tokens || 0).toLocaleString()} tokens</small></div>
      <div className="v1-kpi"><span>Model cost · last {cost.requests} answers</span><strong>{total.primary}</strong><small>{total.secondary || 'USD'} · {Number(cost.tokens || 0).toLocaleString()} tokens</small></div>
      <div className="v1-kpi"><span>Daily budget per user</span><strong>{cost.daily_token_budget ? Number(cost.daily_token_budget).toLocaleString() : 'Off'}</strong><small>{cost.daily_token_budget ? 'tokens' : 'no limit set'}</small></div>
    </div>
    <section className="v1-card"><div className="v1-row v1-between"><h3 className="v1-card-title">Users and cost</h3><span className="v1-muted">{operations.scope === 'all_users' ? 'all users (pseudonymous)' : 'your own rows only'}</span></div>
      {cost.per_user?.length ? <div className="v1-chart-data"><table className="v1-table"><thead><tr><th scope="col">User</th><th scope="col" className="r">Answers</th><th scope="col" className="r">Tokens</th><th scope="col" className="r">Tokens today</th><th scope="col" className="r">Cost</th></tr></thead>
        <tbody>{cost.per_user.map(r => { const m = money(r.usd, rate); return <tr key={r.user}><td>{r.user}</td><td className="r">{r.requests}</td><td className="r">{Number(r.tokens).toLocaleString()}</td>
          <td className="r">{Number(r.tokens_today).toLocaleString()}</td><td className="r">{m.primary}{m.secondary ? <small className="v1-muted"> · {m.secondary}</small> : null}</td></tr>; })}</tbody></table></div>
        : <p className="v1-note">No users with recorded answers yet.</p>}
      <p className="v1-note">{cost.basis} Prices: ${cost.prices_usd_per_1m?.input} in / ${cost.prices_usd_per_1m?.output} out per 1M tokens. No question text is stored here.</p>
    </section>
  </>;
}

function SystemStatus({ health, auth, queue }) {
  const rows = [
    ['Auth0', health?.auth0_active ? 'Active' : auth?.isLocal ? 'Local sign-in' : 'Check', health?.auth0_active || auth?.isLocal, 'roles from the token'],
    ['Postgres', health?.database ? 'Connected' : 'Unavailable', health?.database, 'row-level security on owner'],
    ['pgvector', health?.pgvector ? `${health.vector_rows ?? 0} vectors` : 'Unavailable', health?.pgvector, 'all users'],
    ['LlamaParse', health?.llamaparse ? 'Active' : health?.llamaparse_configured ? 'Configured' : 'Not configured', health?.llamaparse_configured, health?.llamaparse ? 'used at upload' : 'awaiting next upload'],
    ['Live data (MCP)', health?.mcp_gateway ? (health?.mcp_fx_live ? 'Online · live FX' : 'Online') : 'Offline', health?.mcp_gateway, health?.mcp_gateway ? 'market gateway' : (health?.mcp_error ? String(health.mcp_error).slice(0, 80) : 'check required')],
    ['Langfuse', health?.langfuse_initialised ? 'Linked' : health?.langfuse ? 'Configured' : 'Not configured', health?.langfuse_initialised, 'traces'],
    ['Queue', queue ? (queue.running ? `Busy · ${queue.waiting} waiting` : 'Idle') : '—', queue != null, queue ? `one heavy job at a time (limit ${queue.limit})` : ''],
    ['Voice', health?.elevenlabs_tts ? 'Ready' : health?.elevenlabs ? 'Configured' : 'Not configured', health?.elevenlabs_tts, 'STT + TTS'],
  ];
  return <section className="v1-card"><h3 className="v1-card-title">System status</h3>
    <div className="v1-status-grid">{rows.map(([name, value, ok, sub]) => <div key={name} className="v1-status">
      <span className="v1-muted">{name}</span><strong><i className={`v1-dot ${ok ? 'good' : 'bad'}`} aria-hidden="true"/>{value}</strong><small className="v1-muted">{sub}</small></div>)}</div>
  </section>;
}

// v1.1 (M-10): conversation-memory checkpoint health and SLO run history. Aggregates only, never chat content.
function Checkpoints() {
  const [data, setData] = useState(null);
  const [err, setErr] = useState('');
  useEffect(() => { getAdminCheckpoints().then(setData).catch(e => setErr(e.message)); }, []);
  if (err) return <section className="v1-card"><p className="v1-note">{err}</p></section>;
  if (!data) return <section className="v1-card"><p className="v1-note">Loading checkpoint health…</p></section>;
  const p = data.process || {};
  return <>
    <section className="v1-card"><h3 className="v1-card-title">Conversation memory checkpoints</h3>
      <p className="v1-note">{data.note}</p>
      <ul className="v1-bars">
        <li><span>Checkpoint table</span><b>{data.table_installed ? 'installed' : 'not installed'}</b><small className="v1-muted">{data.checkpoint_table}</small></li>
        <li><span>Writes since start</span><b>{p.writes ?? 0}</b><small className="v1-muted">failures {p.failures ?? 0}{p.last_error ? ` · last ${p.last_error}` : ''}</small></li>
        <li><span>Buffer</span><b>{p.buffer_turns} turns</b><small className="v1-muted">summary ≤ {p.summary_chars} chars · keeps {p.keep_checkpoints} per chat</small></li>
        <li><span>Totals</span><b>{data.totals.checkpoints} checkpoints</b><small className="v1-muted">{data.totals.conversations} chats · {data.totals.users} users · {data.totals.bytes} bytes</small></li>
      </ul></section>
    <section className="v1-card"><h3 className="v1-card-title">Per user (pseudonymous)</h3>
      {data.per_user.length ? <table className="v1-table"><thead><tr><th scope="col">User</th><th scope="col">Chats</th><th scope="col">Checkpoints</th><th scope="col">Bytes</th><th scope="col">Last checkpoint</th></tr></thead>
        <tbody>{data.per_user.map(u => <tr key={u.user}><td>{u.user}</td><td>{u.conversations}</td><td>{u.checkpoints}</td><td>{u.bytes}</td><td>{u.last_checkpoint_at?.slice(0, 16).replace('T', ' ') || '—'}</td></tr>)}</tbody></table>
        : <p className="v1-note">{data.admin_function_installed ? 'No checkpoints yet.' : 'Per-user totals appear once the owner SQL (findoc_admin_checkpoints) is installed.'}</p>}</section>
    <section className="v1-card"><h3 className="v1-card-title">SLO run history</h3>
      <table className="v1-table"><thead><tr><th scope="col">Run</th><th scope="col">Met</th><th scope="col">Config</th></tr></thead>
        <tbody>{data.slo_runs.map(r => <tr key={r.id}><td>{r.label}</td><td>{r.met}/{r.total}</td><td>{r.config_version || '—'}</td></tr>)}</tbody></table></section>
  </>;
}

export default function AdminConsole({ health, auth, adminSummary, operations, handoffs, documents }) {
  const [tab, setTab] = useState('overview');
  const [slo, setSlo] = useState(null);
  const [queue, setQueue] = useState(null);
  const [providerHealth, setProviderHealth] = useState(null);
  useEffect(() => {
    let active = true;
    const refresh = () => getAdminProviderHealth().then(data => { if (active) setProviderHealth(data); }).catch(() => { if (active) setProviderHealth(null); });
    refresh();
    const timer = setInterval(refresh, 30000);
    return () => { active = false; clearInterval(timer); };
  }, []);
  useEffect(() => { getAdminSlo().then(setSlo).catch(() => setSlo({ runs: [] })); getQueueState().then(setQueue).catch(() => setQueue(null)); }, []);
  return (
    <div className="v1-page v1-admin">
      <header className="v1-head v1-row v1-between"><div><h1>Admin console</h1><p>Operations, evaluation and system health. Visible to admins only.</p></div><span className="v1-badge">ADMIN ONLY</span></header>
      <Tabs label="Admin console" value={tab} onChange={setTab} tabs={[
        { id: 'overview', label: 'Overview', render: () => <Overview adminSummary={adminSummary} operations={operations} slo={slo} health={health} handoffs={handoffs} documents={documents} providerHealth={providerHealth}/> },
        { id: 'slo', label: 'SLO scorecard', render: () => <Scorecard slo={slo}/> },
        { id: 'arch', label: 'Architecture', render: () => <>
          <ArchitectureFlow provider={providerHealth?.provider || slo?.provider_status?.provider}/>
          <div className="v1-grid2">
            <section className="v1-card"><h3 className="v1-card-title">The five steps</h3><ol className="v1-points">
              <li><b>Sign in.</b> Auth0 issues a token with the user's role; the database only shows that user's rows.</li>
              <li><b>Plan.</b> The orchestrator decides which lane or agents answer the question.</li>
              <li><b>Fetch.</b> Documents are searched, SQL reads table rows, live data fetches prices, the Board runs its agents.</li>
              <li><b>Check.</b> Numbers are computed in code, guardrails and policies are applied, the critic rejects unsupported lines.</li>
              <li><b>Answer.</b> The reply streams with charts and page citations; every step is traced in Langfuse.</li></ol></section>
            <SystemStatus health={health} auth={auth} queue={queue}/>
          </div></> },
        { id: 'usage', label: 'Users and usage', render: () => <Usage operations={operations}/> },
        { id: 'checkpoints', label: 'Checkpoints', render: () => <Checkpoints/> },
      ]}/>
    </div>
  );
}
