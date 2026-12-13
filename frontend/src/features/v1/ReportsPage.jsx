// My reports v1 (V1ReportsDashboard / V1ReportsAsk / V1ReportsPolicy). Left: "Your documents" (sticky, list scrolls).
// Right: the selected document — header, 5 points with page chips, then tabs: company reports Dashboard / Risks / Ask,
// policies Summary / Rules and limits / Ask. Everything shown comes from what the backend extracted, with its page.
import { useCallback, useEffect, useMemo, useState } from 'react';
import { Plus, Search, Trash2 } from 'lucide-react';
import { getAuditorIntelligence, getDashboard, getRedFlags, getResearchStatements, getResearchWorkspace, getKeyNumbers, getSuggestedQuestions, listPinnedCharts, openDocument, saveMetricChoices, unpinChart } from '../../services/api';
import ChartAnswerCard from './ChartAnswerCard.jsx';
import ReportVisuals from './ReportVisuals.jsx';
import { PageChip, Reveal, SplitLayout, Tabs } from './V1Parts.jsx';
import { TYPE_LABEL, TYPE_SHORT, changeText, cleanText, docStatus, docType, filterDocs, fivePoints, formatMetric, groupDocs, keyNumbers, missingMetrics, periodBadge } from './reportsData.mjs';

const FILTERS = [['all', 'All'], ['results', 'Results'], ['annual', 'Annual'], ['policies', 'Policies']];
const SEVERITY = { high: 'bad', medium: 'warn', low: 'good' };

function DocumentsPanel({ documents, selectedId, onSelect, onUpload, onPasteLink, onCompare, onDelete, uploadJob }) {
  const [query, setQuery] = useState('');
  const [filter, setFilter] = useState('all');
  const [ticked, setTicked] = useState([]);
  const shown = filterDocs(documents, query, filter);
  const groups = groupDocs(shown);
  const count = k => filterDocs(documents, '', k).length;
  return (
    <aside className="v1h-panel v1-docs" aria-label="Your documents">
      <div className="v1h-head">
        <h2 className="v1-docs-title">Your documents</h2>
        <button type="button" className="v1-btn v1-primary v1-docs-upload" onClick={onUpload}><Plus size={15} aria-hidden="true"/> Upload PDF</button>
        <button type="button" className="v1-btn v1-btn-sm" onClick={onPasteLink}>Paste a PDF link</button>
        <p className="v1-note">PDF only · up to 150 pages / 25 MB · stays private to you</p>
        <label className="v1h-search"><Search size={14} aria-hidden="true"/><span className="sr-only">Search documents</span>
          <input type="search" placeholder="Search documents" value={query} onChange={e => setQuery(e.target.value)}/></label>
        <div className="v1-row" role="group" aria-label="Filter documents">
          {FILTERS.map(([k, l]) => <button key={k} type="button" className="v1-chip" aria-pressed={filter === k} onClick={() => setFilter(k)}>{l}{k === 'all' ? ` ${count('all')}` : ''}</button>)}
        </div>
      </div>
      <div className="v1h-list">
        {!shown.length && <p className="v1h-note">{documents.length ? 'No match.' : 'No documents yet. Upload a PDF to start.'}</p>}
        {groups.map(g => <div key={g.label} className="v1h-group" role="group" aria-label={g.label}>
          <h3>{g.label}{g.label === 'Policies' ? ` (${g.items.length})` : ''}</h3>
          {g.items.map(d => {
            const st = docStatus(d, uploadJob);
            const t = docType(d);
            return <div key={d.document_id} className={`v1-doc ${selectedId === d.document_id ? 'active' : ''}`}>
              <input type="checkbox" aria-label={`Tick ${cleanText(d.display_name)} to compare`} checked={ticked.includes(d.document_id)}
                onChange={e => setTicked(x => (e.target.checked ? [...x.filter(i => i !== d.document_id), d.document_id].slice(-2) : x.filter(i => i !== d.document_id)))}/>
              <button type="button" className="v1-doc-open" aria-current={selectedId === d.document_id ? 'true' : undefined} onClick={() => onSelect(d.document_id)}>
                <span className="v1-doc-name">{cleanText(d.display_name || d.filename)}</span>
                <span className="v1-row v1-doc-meta"><span className="v1-badge">{TYPE_SHORT[t].toUpperCase()}</span>
                  {d.page_count ? <span>{d.page_count} p</span> : null}
                  {st.state === 'ready' && <span>Ready</span>}
                  {st.state === 'reading' && <span>Reading{st.pct ? ` ${st.pct}%` : '…'}</span>}
                  {st.state === 'failed' && <span className="v1-doc-fail">Could not read · <span className="v1h-link" role="link" tabIndex={0}
                    onClick={e => { e.stopPropagation(); onUpload(); }} onKeyDown={e => { if (e.key === 'Enter') { e.stopPropagation(); onUpload(); } }}>Retry</span></span>}
                </span>
                {st.state === 'reading' && st.pct && <span className="v1-doc-bar" aria-hidden="true"><i style={{ width: `${st.pct}%` }}/></span>}
              </button>
              {onDelete && d.can_delete !== false && <button type="button" className="v1h-more document-delete" aria-label={`Delete ${cleanText(d.display_name || d.filename)}`}
                title="Delete this document" onClick={() => onDelete(d)}><Trash2 size={14} aria-hidden="true"/></button>}
            </div>;
          })}
        </div>)}
        <div className="v1-docs-compare">
          <span className="v1-note">Tick 2 documents to</span>
          <button type="button" className="v1-btn v1-btn-sm" disabled={ticked.length !== 2} onClick={() => onCompare(ticked)}>Compare them</button>
        </div>
      </div>
    </aside>
  );
}

function useDocData(doc, wantRisks) {
  const [data, setData] = useState({ loading: true });
  const [risks, setRisks] = useState({ loading: false });
  useEffect(() => {
    if (!doc) return undefined;
    let live = true;
    setData({ loading: true }); setRisks({ loading: false });
    const policy = docType(doc) === 'policy';
    const jobs = policy ? [getDashboard(2024, doc.document_id)]
      : [getResearchWorkspace(doc.document_id), getResearchStatements(doc.document_id), getSuggestedQuestions(doc.document_id), getKeyNumbers(doc.document_id)];
    Promise.allSettled(jobs).then(r => {
      if (!live) return;
      const v = i => (r[i]?.status === 'fulfilled' ? r[i].value : null);
      setData(policy ? { loading: false, dashboard: v(0), error: !v(0) }
        : { loading: false, workspace: v(0), statements: v(1)?.statements || null, error: !v(0), keyNumbers: v(3),
            // 3.2: questions built from the report's own tables first (each answerable exactly), then the general ones.
            questions: [...new Set([...(v(3)?.suggested_questions || []), ...(v(2)?.questions || [])])] });
    });
    return () => { live = false; };
  }, [doc?.document_id]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    if (!doc || !wantRisks || risks.loaded || risks.loading || docType(doc) === 'policy') return undefined;
    let live = true;
    setRisks({ loading: true });
    Promise.allSettled([getRedFlags(doc.document_id), getAuditorIntelligence(doc.document_id)]).then(r => {
      if (live) setRisks({ loading: false, loaded: true, flags: r[0].status === 'fulfilled' ? r[0].value : null, auditor: r[1].status === 'fulfilled' ? r[1].value : null,
        error: r[0].status !== 'fulfilled' });
    });
    return () => { live = false; };
  }, [doc?.document_id, wantRisks]); // eslint-disable-line react-hooks/exhaustive-deps
  return { ...data, ...risks, loading: data.loading, risksLoading: risks.loading };
}

function Statement({ title, rows }) {
  if (!rows?.length) return null;
  return <section className="v1-card"><h3 className="v1-card-title">{title} (as reported)</h3>
    <div className="v1-chart-data"><table className="v1-table"><thead><tr><th scope="col">Line item</th><th scope="col">Period</th><th scope="col" className="r">Value</th><th scope="col">Source</th></tr></thead>
      <tbody>{rows.map((r, i) => <tr key={`${i}-${r.metric}`}><td>{cleanText(r.metric)}</td><td>{cleanText(r.period)}</td><td className="r">{formatMetric(r)}</td><td><PageChip page={r.page}/></td></tr>)}</tbody></table></div>
  </section>;
}

const allMetrics = data => [...(data.workspace?.metrics || []), ...Object.values(data.statements || {}).flat()];

const fmtKey = k => (k.value == null ? '' : formatMetric({ value: k.value, unit: k.unit, metric: k.name }));
const fromEndpoint = kn => (kn?.found || []).map(k => ({ name: k.name, value: fmtKey(k), page: k.page ?? null, period: k.period || '',
  change: k.change || null, prior: k.prior != null ? fmtKey({ value: k.prior, unit: k.unit }) : null }));

function ChooseMetrics({ kn, onSaved }) {
  const [open, setOpen] = useState(false);
  const [picked, setPicked] = useState(() => new Set((kn?.chosen || []).map(c => c.name)));
  const [state, setState] = useState('');
  if (!kn?.choices_available) return null;
  const options = kn.available_metrics || [];
  return <div className="v1-choose">
    <button type="button" className="v1-btn v1-btn-sm v1-btn-ghost" aria-expanded={open} onClick={() => setOpen(o => !o)}>Choose metrics</button>
    {open && <div className="v1-choose-list" role="group" aria-label="Metrics to show on every report">
      {options.length ? options.map(o => <label key={o} className="v1-check"><input type="checkbox" checked={picked.has(o)}
        onChange={e => setPicked(p => { const n = new Set(p); e.target.checked ? n.add(o) : n.delete(o); return n; })}/> {cleanText(o)}</label>)
        : <p className="v1-note">This report has no other metrics to choose.</p>}
      <button type="button" className="v1-btn v1-btn-sm" disabled={state === 'saving'} onClick={async () => {
        setState('saving'); try { await saveMetricChoices([...picked].slice(0, 8)); setState('saved'); onSaved?.(); setOpen(false); } catch { setState('error'); } }}>
        {state === 'error' ? 'Could not save · retry' : 'Save (up to 8)'}</button>
    </div>}
  </div>;
}

function CompanyDashboard({ data, onOpenPage, onAsk, onSelectMetric, doc, documents = [] }) {
  if(data.workspace?.empty)return <p role="status">No data for this year yet</p>;
  const metrics = allMetrics(data);
  const [kn, setKn] = useState(data.keyNumbers || null);
  const reload = () => getKeyNumbers(doc.document_id).then(setKn).catch(() => {});
  const keys = kn?.found ? fromEndpoint(kn) : keyNumbers(metrics);
  const missing = kn?.not_in_document || missingMetrics(metrics);
  const chosen = kn?.chosen || [];
  const st = data.statements || {};
  const present = [['income_statement', 'Profit and loss'], ['balance_sheet', 'Balance sheet'], ['cash_flow', 'Cash flow']].filter(([k]) => st[k]?.length);
  const absent = [['income_statement', 'profit and loss'], ['balance_sheet', 'balance sheet'], ['cash_flow', 'cash flow']].filter(([k]) => !st[k]?.length).map(([, l]) => l);
  return <>
    <section className="v1-card">
      <div className="v1-row v1-between"><h3 className="v1-card-title">Key numbers found in this report ({keys.length})</h3><ChooseMetrics kn={kn} onSaved={reload}/></div>
      {keys.length ? <div className="v1-keys">{keys.map((k, i) => <Reveal key={k.name} index={i} className="v1-key" role={onSelectMetric ? 'button' : undefined}
        tabIndex={onSelectMetric ? 0 : undefined} title={onSelectMetric ? `Select ${k.name} for Fin` : undefined}
        onClick={() => onSelectMetric?.({ metric: k.name, documentId: doc.document_id, company: data.workspace?.company, period: k.period, value: k.value, evidence: { documentId: doc.document_id, page: k.page } })}
        onKeyDown={e => { if (e.key === 'Enter') onSelectMetric?.({ metric: k.name, documentId: doc.document_id, company: data.workspace?.company, period: k.period, value: k.value, evidence: { documentId: doc.document_id, page: k.page } }); }}>
        <div className="v1-row v1-between"><span className="v1-muted">{k.name}</span><PageChip page={k.page} onOpen={onOpenPage}/></div>
        <strong>{k.value}</strong>
        {k.change ? <span className={k.change.value >= 0 ? 'v1-up' : 'v1-down'}>{changeText(k.change)}{k.prior ? ` vs ${k.prior}` : ''}</span> : <span className="v1-muted">{cleanText(k.period)}</span>}
      </Reveal>)}</div> : <p className="v1-note">No standard key numbers were found in this report. Ask about it in the Ask tab.</p>}
      {chosen.length > 0 && <div className="v1-keys" aria-label="Your chosen metrics">{chosen.map(c => <div key={c.name} className="v1-key">
        <div className="v1-row v1-between"><span className="v1-muted">{cleanText(c.name)}</span>{c.page != null && <PageChip page={c.page} onOpen={onOpenPage}/>}</div>
        {c.not_in_document ? <span className="v1-muted">Not in this document</span> : <strong>{fmtKey(c)}</strong>}</div>)}</div>}
      {missing.length > 0 && <p className="v1-note">Not in this report: {missing.join(', ').toLowerCase()}. <button type="button" className="v1h-link"
        onClick={() => onAsk(`Fetch ${missing.slice(0, 3).join(', ').toLowerCase()} for ${data.workspace?.company || 'this company'} from public data`)}>Ask FinDoc to fetch them from public data</button></p>}
    </section>
    <ReportVisuals doc={doc} siblings={documents} onOpenPage={onOpenPage}/>
    <PinnedCharts doc={doc} onOpenPage={onOpenPage}/>
    {present.map(([k, l]) => <Statement key={k} title={l} rows={st[k]}/>)}
    {present.length > 0 && absent.length > 0 && <p className="v1-note">{absent.join(' and ').replace(/^./, c => c.toUpperCase())} {absent.length > 1 ? 'are' : 'is'} not in this report, so {absent.length > 1 ? 'they are' : 'it is'} hidden.</p>}
  </>;
}

function PinnedCharts({ doc, onOpenPage }) {
  const [state, setState] = useState({ loading: true, charts: [], available: true });
  const load = useCallback(() => {
    listPinnedCharts(doc.document_id).then(r => setState({ loading: false, charts: r.charts || [], available: r.available !== false }))
      .catch(() => setState({ loading: false, charts: [], available: true }));
  }, [doc.document_id]);
  useEffect(() => { load(); }, [load]);
  if (state.loading || !state.available) return null;
  return <section className="v1-card" aria-label="Pinned charts"><h3 className="v1-card-title">Pinned charts ({state.charts.length})</h3>
    {state.charts.length ? state.charts.map(c => <div key={c.id} className="v1-pinned">
      <ChartAnswerCard card={c.spec} onOpenPage={onOpenPage}/>
      <button type="button" className="v1-btn v1-btn-sm v1-btn-ghost" onClick={() => unpinChart(doc.document_id, c.id).then(load)}>Remove from dashboard</button>
    </div>) : <p className="v1-note">No pinned charts yet. Ask for a chart in the Ask tab and choose "Add to report dashboard".</p>}
  </section>;
}

function CompanyRisks({ data, onOpenPage }) {
  const flags = data.flags?.document_red_flags || [];
  const a = data.auditor || {};
  const remarks = [...(a.key_audit_matters || []), ...(a.qualifications || [])];
  const hasAuditor = Boolean(a.opinion || a.auditor || a.going_concern || remarks.length);
  return <>
    <section className="v1-card"><h3 className="v1-card-title">Risks in this report</h3>
      {flags.length ? <ul className="v1-risks">{flags.map((f, i) => <li key={i}><span className={`v1-pill ${SEVERITY[String(f.severity).toLowerCase()] || 'warn'}`}>{f.severity}</span>
        <span><b>{cleanText(f.category)}</b> · {cleanText(f.signal)}</span> <PageChip page={f.page} onOpen={onOpenPage}/></li>)}</ul>
        : <p className="v1-note">No risk signals were found in this report.</p>}
      {data.flags?.summary && <p className="v1-note">{cleanText(data.flags.summary)}</p>}
    </section>
    <section className="v1-card"><h3 className="v1-card-title">Auditor remarks</h3>
      {hasAuditor ? <>
        {a.auditor && <p className="v1-note">Auditor: {cleanText(a.auditor)}{a.opinion ? ` · opinion: ${cleanText(a.opinion)}` : ''}</p>}
        {a.going_concern && <p className="v1-note">Going concern: {cleanText(String(a.going_concern))}</p>}
        {remarks.length > 0 && <ul className="v1-risks">{remarks.map((r, i) => <li key={i}><span>{cleanText(r.title || r.matter || r.text || String(r))}</span> <PageChip page={r.page} onOpen={onOpenPage}/></li>)}</ul>}
      </> : <p className="v1-note">This report has no auditor remarks.</p>}
    </section>
  </>;
}

function AskTab({ suggestions, onAsk, renderAsk, doc }) {
  return <>
    {suggestions?.length > 0 && <div className="v1-row" role="group" aria-label="Suggested questions"><span className="v1-muted">Try:</span>
      {suggestions.slice(0, 4).map(q => <button key={q} type="button" className="v1-chip" onClick={() => onAsk(q)}>{cleanText(q)}</button>)}</div>}
    {renderAsk ? renderAsk(doc) : null}
  </>;
}

function PolicySummary({ dash, onOpenPage, onAsk }) {
  const groups = dash?.policy_summary || [];
  const limits = groups.find(g => /limit/i.test(g.label)) || groups[0];
  const sorted = dash?.limits_sorted || [];
  return <>
    <section className="v1-card v1-accent"><p className="v1-label">What this policy does</p>
      <p className="v1-takeaway">{groups.length ? `Sets ${groups.map(g => g.label.toLowerCase()).join(', ').replace(/, ([^,]*)$/, ' and $1')} for FinDoc portfolios.` : 'Sets rules for FinDoc portfolios.'}</p>
      {dash?.note && <p className="v1-note">{cleanText(dash.note)}</p>}
      <div className="v1-row"><span className="v1-chip">Used by: Portfolio check-up · Investment Board</span></div>
    </section>
    {sorted.length > 0 ? <section className="v1-card"><div className="v1-row v1-between"><h3 className="v1-card-title">Key limits</h3><span className="v1-muted">strictest first</span></div>
      <ol className="v1-rules">{sorted.map(it => <li key={`${it.rank}-${it.page}`}><span>{cleanText(it.text)}<br/><span className="v1-muted">What it means for you: {it.meaning}</span></span>
        <PageChip page={it.page} onOpen={onOpenPage}/></li>)}</ol></section>
      : limits && <section className="v1-card"><div className="v1-row v1-between"><h3 className="v1-card-title">{limits.label}</h3><span className="v1-muted">as written in the policy</span></div>
      <ul className="v1-rules">{limits.items.map((it, i) => <li key={i}><span>{cleanText(it.text)}</span><PageChip page={it.page} onOpen={onOpenPage}/></li>)}</ul></section>}
    <section className="v1-card"><h3 className="v1-card-title">Ask this policy</h3>
      <div className="v1-row">{['List the limits from strictest to loosest', 'Can I hold 15% in one stock?', 'What changes for a high-risk investor?'].map(q =>
        <button key={q} type="button" className="v1-chip" onClick={() => onAsk(q)}>{q}</button>)}</div></section>
  </>;
}

function PolicyRules({ dash, onOpenPage }) {
  const groups = dash?.policy_summary || [];
  if (!groups.length) return <p className="v1-note">No numbered rules were found on these pages. Ask a question about this policy to search its full text.</p>;
  return groups.map(g => <section key={g.key} className="v1-card"><h3 className="v1-card-title">{g.label}</h3>
    <ul className="v1-rules">{g.items.map((it, i) => <li key={i}><span>{cleanText(it.text)}</span><PageChip page={it.page} onOpen={onOpenPage}/></li>)}</ul></section>);
}

function DocumentView({ doc, documents = [], isAdmin, onCompare, onBoard, onAsk, renderAsk, onAdminModules, onSelectMetric }) {
  const policy = docType(doc) === 'policy';
  const [tab, setTab] = useState(policy ? 'summary' : 'dashboard');
  const data = useDocData(doc, tab === 'risks');
  useEffect(() => { setTab(policy ? 'summary' : 'dashboard'); }, [doc.document_id, policy]);
  const openPage = page => openDocument(doc.document_id, page).catch(e => window.alert(e.message));
  const ws = data.workspace;
  const period = policy ? '' : periodBadge(ws?.period, ws?.year || doc.fiscal_year);
  const points = policy ? [] : fivePoints(allMetrics(data), data.flags?.document_red_flags || []);
  const busy = <div className="v1-shimmer" aria-hidden="true"><span/><span/></div>;
  const ask = q => { setTab('ask'); onAsk(q, doc); };
  const tabs = policy
    ? [{ id: 'summary', label: 'Summary', render: () => <PolicySummary dash={data.dashboard} onOpenPage={openPage} onAsk={ask}/> },
       { id: 'rules', label: 'Rules and limits', render: () => <PolicyRules dash={data.dashboard} onOpenPage={openPage}/> },
       { id: 'ask', label: 'Ask', render: () => <AskTab suggestions={['List the limits from strictest to loosest']} onAsk={ask} renderAsk={renderAsk} doc={doc}/> }]
    : [{ id: 'dashboard', label: 'Dashboard', render: () => (data.loading ? busy : <CompanyDashboard data={data} doc={doc} documents={documents} onSelectMetric={onSelectMetric} onOpenPage={openPage} onAsk={q => onAsk(q, null)}/>) },
       { id: 'risks', label: 'Risks', render: () => (data.risksLoading || !data.loaded ? busy : <CompanyRisks data={data} onOpenPage={openPage}/>) },
       { id: 'ask', label: 'Ask', render: () => <AskTab suggestions={data.questions} onAsk={ask} renderAsk={renderAsk} doc={doc}/> }];
  return (
    <div className="v1-docview">
      <header className="v1-dochead">
        <h1>{cleanText(doc.display_name || doc.filename)}</h1>
        <div className="v1-row v1-docbadges">
          <span className="v1-badge">{TYPE_LABEL[docType(doc)].toUpperCase()}</span>
          {period && <span className="v1-badge">{period}</span>}
          <span className="v1-muted">{[doc.page_count ? `${doc.page_count} pages` : '',
            doc.parse?.tables_found != null ? `${doc.parse.tables_found} table${doc.parse.tables_found === 1 ? '' : 's'}` : '',
            doc.parse?.image_charts_read ? `${doc.parse.image_charts_read} chart${doc.parse.image_charts_read === 1 ? '' : 's'} read from images` : '',
            doc.parse?.ocr_pages?.length ? `${doc.parse.ocr_pages.length} scanned page${doc.parse.ocr_pages.length === 1 ? '' : 's'} OCR` : '',
            doc.created_at ? `read ${new Date(doc.created_at).toLocaleDateString('en-IN', { day: 'numeric', month: 'short' })}` : ''].filter(Boolean).join(' · ')}</span>
          {doc.parse && (doc.parse.fallback
            ? <span className="v1-pill warn" title={doc.parse.fallback_reason || ''}>Read without LlamaParse: {cleanText(doc.parse.fallback_reason || doc.parse.parser)}</span>
            : <span className="v1-pill good">Read by {doc.parse.parser}</span>)}
        </div>
        <div className="v1-row">
          <button type="button" className="v1-btn" onClick={() => onCompare([doc.document_id])}>Compare</button>
          <button type="button" className="v1-btn" onClick={() => onBoard(doc)}>Send to Investment Board</button>
          <button type="button" className="v1-btn" onClick={() => openPage(1)}>Download PDF</button>
          {isAdmin && !policy && <button type="button" className="v1-btn v1-btn-sm" onClick={() => onAdminModules(doc)}>Detailed modules (admin)</button>}
        </div>
      </header>
      {!policy && <section className="v1-card"><p className="v1-label">In {points.length || 5} {points.length === 1 ? "point" : "points"}</p>
        {data.loading ? busy
          : points.length ? <ol className="v1-points">{points.map((p, i) => <li key={i}>{cleanText(p.text)} <PageChip page={p.page} onOpen={openPage}/></li>)}</ol>
          : <p className="v1-note">FinDoc found no key figures to summarise in this report yet. Ask about it in the Ask tab.</p>}
      </section>}
      {data.loading && policy ? <div className="v1-shimmer" aria-hidden="true"><span/><span/></div> : <Tabs label="Document views" tabs={tabs} value={tab} onChange={setTab}/>}
    </div>
  );
}

export default function ReportsPage({ documents = [], selectedId, onSelect, onUpload, onPasteLink, onCompare, onBoard, onAsk, renderAsk, uploadJob, isAdmin, onAdminModules, onDelete, onSelectMetric }) {
  const doc = useMemo(() => documents.find(d => d.document_id === selectedId) || documents.find(d => docType(d) !== 'policy') || documents[0], [documents, selectedId]);
  return (
    <div className="v1-page v1-reports">
      <SplitLayout className="v1-side-left" label="My reports" side={<DocumentsPanel documents={documents} selectedId={doc?.document_id} onSelect={onSelect}
        onUpload={onUpload} onPasteLink={onPasteLink} onCompare={onCompare} onDelete={onDelete} uploadJob={uploadJob}/>}>
        {doc ? <DocumentView key={doc.document_id} doc={doc} documents={documents} isAdmin={isAdmin} onCompare={onCompare} onBoard={onBoard} onAsk={onAsk} renderAsk={renderAsk} onAdminModules={onAdminModules} onSelectMetric={onSelectMetric}/>
          : <section className="v1-card"><h1 className="v1-card-title">My reports</h1><p className="v1-note">Upload a company report or a policy PDF to see its key numbers, risks and rules here.</p>
              <div className="v1-row"><button type="button" className="v1-btn v1-primary" onClick={onUpload}>Upload PDF</button><button type="button" className="v1-btn" onClick={onPasteLink}>Paste a PDF link</button></div></section>}
      </SplitLayout>
    </div>
  );
}
