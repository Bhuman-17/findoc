import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {webSourceUrl} from './webSource.mjs';
import {sourceLocation} from './sourceLocation.mjs';
import {
  Activity, BarChart3, BookOpen, Bot, BrainCircuit, Building2, CheckCircle2, ChevronRight,
  CircleDollarSign, Clock3, Cpu, Database, FileSearch, FileText, Gauge, History, LogIn, LogOut,
  MessageSquarePlus, PanelRight, Paperclip, RefreshCw, Search, Send, ShieldAlert, ShieldCheck, Sparkles, Mic, MicOff, Headphones, VolumeX, Sun, Moon, Monitor,
  Table2, Trash2, TrendingUp, Upload, UserRound, Workflow, X, Zap, GitCompareArrows, FileDown, ClipboardCheck, Network, Calculator, Layers3, Globe, Copy, Check
} from 'lucide-react';
import {
  Bar, BarChart, CartesianGrid, Cell, Line, LineChart, ResponsiveContainer, Tooltip,
  XAxis, YAxis
} from 'recharts';


import ReactMarkdown from 'react-markdown';
import FinancialResearchReport,{publicSourceUrl} from '../investment/FinancialResearchReport';
import remarkGfm from 'remark-gfm';
import { openDocument } from '../../services/api';
import FinArtifact from '../../fin/FinArtifact';
import { answerFigures, evidenceStatus } from './answerPresentation';
import { AnswerCards, FollowupChips } from './AnswerCards.jsx';
import { cardList } from './answerCards.mjs';
import { cleanAnswer, citationMarkdown, copyText, sourceCard, sourceChips, sourceTitles, DISCLAIMER } from './answerText.mjs';
import { answeredIn, boxedKind, documentQuotes, excerptBlocks, splitHeadline, statusPill } from './designV2.mjs';

// B-20 (v1.1): excerpts with markdown tables render as a small table instead of raw "|a|b|" text.
export function Excerpt({ text, as: Tag = 'p' }) {
  const blocks = excerptBlocks(text);
  return <>{blocks.map((b, i) => b.type === 'table'
    ? <table key={i} className="excerpt-table"><tbody>{b.rows.map((r, j) => <tr key={j}>{r.map((c, k) => j === 0 ? <th key={k} scope="col">{c}</th> : <td key={k}>{c}</td>)}</tr>)}</tbody></table>
    : <Tag key={i}>{b.text}</Tag>)}</>;
}

// Quoted page from the user's document, with "Open page N" and the other cited pages (design p10).
function DocumentQuote({ payload }) {
  const quotes = useMemo(() => documentQuotes(payload), [payload]);
  const [index, setIndex] = useState(0);
  const [hidden, setHidden] = useState(false);
  if (!quotes.length || hidden) return null;
  const q = quotes[Math.min(index, quotes.length - 1)];
  return <aside className="doc-quote" aria-label="Quoted passage">
    <div className="doc-quote-head"><strong>{q.title}{q.page != null ? ` · page ${q.page}` : ''}</strong><button className="icon-btn" aria-label="Hide quoted passage" onClick={() => setHidden(true)}><X size={15}/></button></div>
    <blockquote><Excerpt text={q.excerpt} as="span"/></blockquote>
    <div className="doc-quote-actions">
      {q.documentId && <button onClick={() => openDocument(q.documentId, q.page).catch(() => {})}><FileText size={15}/> {q.page != null ? `Open page ${q.page}` : 'Open document'}</button>}
      {quotes.length > 1 && <button className="ghost" onClick={() => setIndex(i => (i + 1) % quotes.length)}>Next match ({(index % quotes.length) + 1} of {quotes.length})</button>}
    </div>
  </aside>;
}
import { routeMeta } from '../shared/financeUI';
export function SourceCard({ source }) {
  // Agent web sources may come from any public HTTPS publisher; curated research keeps its host allowlist.
  const external=!source.document_id&&(source.source_type==='WEB'?webSourceUrl(source.source_ref):publicSourceUrl({url:source.source_ref,page:source.page_number}));
  return (
    <div className="source-card">
      <div className="source-icon">{source.source_type === 'SQL' ? <Database size={17}/> : source.source_type === 'MCP' ? <Zap size={17}/> : source.source_type === 'WEB' ? <Globe size={17}/> : <FileText size={17}/>}</div>
      <div className="source-copy">
        <strong>{source.title}</strong>
        <span>{sourceLocation(source)}</span>
        {source.excerpt && <Excerpt text={source.excerpt}/>}
        {external&&<a className="source-open" href={external} target="_blank" rel="noopener noreferrer">Open original source{source.page_number?` · PDF page ${source.page_number}`:''}</a>}
        {source.document_id && <button className="source-open" onClick={() => openDocument(source.document_id, source.page_number).catch(err => alert(err.message))}><FileSearch size={12}/> Open source{source.page_number ? ` · page ${source.page_number}` : ''}</button>}
      </div>
    </div>
  );
}

export function EvidenceCard({ item }) {
  return (
    <div className="evidence-card">
      <div className="evidence-top"><span>{item.evidence_id}</span><small>{item.source_type}</small></div>
      <strong>{item.metric}</strong>
      <div className="evidence-value">{item.display_value}</div>
      <p>{item.period || 'Selected period'} · {item.source}</p>
      {item.formula && <code>{item.formula}</code>}
    </div>
  );
}

export function AuditPanel({ audit }) {
  if (!audit) return <div className="empty-panel">Run an analysis to inspect its audit trail.</div>;
  const rows = [
    ['Route', audit.route],
    ['Route reason', audit.route_reason || '—'],
    ['Query rewritten', audit.query_rewritten ? 'Yes' : 'No'],
    ['Router confidence', `${Math.round((audit.router_confidence || 0) * 100)}%`],
    ['Answer confidence', `${Math.round((audit.answer_confidence || 0) * 100)}%`],
    ['Retrieval', audit.retrieval?.fusion || '—'],
    ['Retrieved chunks', audit.retrieval?.chunks ?? 0],
    ['Numeric verification', audit.numeric_verification?.verified ? 'Passed' : 'Review'],
    ['Citation verification', audit.citation_verification?.verified ? 'Passed' : 'Review'],
    ['MCP used', audit.mcp_used ? 'Yes' : 'No'],
    ['LLM input tokens', Number(audit.token_usage?.input_tokens || 0).toLocaleString()],
    ['LLM output tokens', Number(audit.token_usage?.output_tokens || 0).toLocaleString()],
    ['LLM total tokens', Number(audit.token_usage?.total_tokens || 0).toLocaleString()],
    ['LLM calls', audit.token_usage?.llm_calls ?? 0],
    ['LLM model', Object.keys(audit.token_usage?.models || {}).join(', ') || 'No LLM call'],
    ['Latency', `${audit.latency_ms || 0} ms`],
    ['Trace ID', audit.trace_id]
  ];
  return <div className="audit-list">{rows.map(([k,v]) => <div className="audit-row" key={k}><span>{k}</span><strong>{String(v)}</strong></div>)}</div>;
}

export function RichAnswer({ content, titles = null, plain = false }) {
  // Assistant text: audit headings and source dumps removed, [M1] tags shown as small chips.
  const text = plain ? String(content || '') : citationMarkdown(cleanAnswer(content));
  const components = {
    a: ({ href = '', children }) => href.startsWith('#cite-')
      ? <span className="cite-chip" title={titles?.[href.slice(6)] || 'Source'}>{children}</span>
      : href.startsWith('#conversation=') ? <a href={href}>{children}</a>
      : <a href={href} target="_blank" rel="noopener noreferrer">{children}</a>,
  };
  return <div className={`rich-answer markdown-answer${plain ? '' : ' assistant-answer'}`}><ReactMarkdown remarkPlugins={[remarkGfm]} components={components}>{text}</ReactMarkdown></div>;
}

function GeneratedChart({ chart }) {
  const entries = Array.isArray(chart?.data) ? chart.data.filter(p => Number.isFinite(Number(p.value))) : [];
  if (!entries.length) return null;
  return <div className="fin-generated-chart" role="figure" aria-label={chart.title || 'Financial chart'}>
    <div className="fin-generated-chart-header"><BarChart3 size={17}/><strong>{chart.title}</strong><span>{chart.unit || 'As reported'}</span></div>
    <ResponsiveContainer width="100%" height={240}>
      <LineChart data={entries} margin={{top:14,right:22,bottom:12,left:10}}>
        <CartesianGrid strokeDasharray="3 3" vertical={false} stroke="var(--fd-border)"/>
        <XAxis dataKey="period" tick={{fill:'var(--fd-muted)',fontSize:12}}/>
        <YAxis tick={{fill:'var(--fd-muted)',fontSize:12}} domain={['auto','auto']}/>
        <Tooltip contentStyle={{background:'var(--fd-panel)',color:'var(--fd-text)',border:'1px solid var(--fd-border)',borderRadius:10}}/>
        <Line type="monotone" dataKey="value" stroke="var(--fd-accent)" strokeWidth={3} dot={{r:5}} connectNulls={false}/>
      </LineChart>
    </ResponsiveContainer>
    <small>{chart.source || 'Verified structured workspace data'} · Only available reporting periods are shown. Missing periods are never interpolated.</small>
  </div>;
}

// v1.1 (M-09): the real steps of this run (plan, pages read, specialists, critic, checks), from the audit only.
// `open`/`onToggle`: Mobile v3 opens it from the answer's quiet action row ("How I worked it out").
export function HowWorked({ steps, open, onToggle }) {
  if (!Array.isArray(steps) || steps.length < 2) return null;
  return <details className="how-worked" open={open || undefined} onToggle={onToggle ? e => onToggle(e.currentTarget.open) : undefined}><summary>How I worked this out</summary>
    <ol>{steps.map((s, i) => <li key={i}><b>{s.title}</b>{s.detail ? <span> — {s.detail}</span> : null}</li>)}</ol>
  </details>;
}

export function Message({ message, onInspect, isAdmin=false, onPinArtifact, onOpenBoard, onBoardChoice, onRetry }) {
  const [copyStatus,setCopyStatus]=useState('');
  const [howOpen,setHowOpen]=useState(false);
  const copy=async()=>{try{await navigator.clipboard.writeText(copyText(message.content||''));setCopyStatus('Copied');setTimeout(()=>setCopyStatus(''),1800);}catch{setCopyStatus('Copy unavailable; select the answer text to copy.');}};
  const isUser = message.role === 'user';
  const payload = message.payload;
  const meta = payload ? routeMeta(payload.route) : null;
  const RouteIcon = meta?.icon;
  // Cards already show the key figures; avoid repeating them as figure tiles.
  const figures = cardList(payload).length ? [] : answerFigures(payload);
  const check = evidenceStatus(payload);
  // Design v2: one status pill ("Live prices · 3 sources", "Exact calculation", ...) and the answer
  // time; review warnings stay in the admin view.
  const friendly = payload?.ok === false ? { tone: 'warning', label: 'AI unavailable' } : (isAdmin ? check : statusPill(payload));
  const took = isUser ? '' : answeredIn(payload);
  const boxed = isUser ? null : boxedKind(payload);
  // Bold first sentence, then the cards, then the rest of the text (design v2, pages 3-16).
  const { headline, rest } = !isUser && !message.draft && !boxed ? splitHeadline(cleanAnswer(message.content)) : { headline: '', rest: message.content };
  const chips = isUser ? [] : sourceChips(payload);
  const card = isUser ? null : sourceCard(payload);
  const howSteps = payload?.audit?.how_worked;
  const hasHow = Array.isArray(howSteps) && howSteps.length >= 2;
  return (
    <div className={`message-row ${isUser ? 'user' : 'assistant'}${boxed ? ` answer-boxed boxed-${boxed}` : ''}`}>
      <div className="avatar">{isUser ? <UserRound size={17}/> : <BrainCircuit size={17}/>}</div>
      <div className="message-wrap">
        {!isUser && payload && <div className="message-meta">{isAdmin && <span className={`route-chip route-${payload.route?.toLowerCase()}`}><RouteIcon size={13}/>{meta.label}</span>}{friendly && <span data-evidence-status={friendly.tone}>{friendly.tone === 'success' || friendly.tone === 'live' ? <ShieldCheck size={13}/> : friendly.tone === 'warning' || friendly.tone === 'error' || friendly.tone === 'danger' ? <ShieldAlert size={13}/> : friendly.tone === 'calc' ? <Calculator size={13}/> : friendly.tone === 'docs' ? <FileText size={13}/> : <Sparkles size={13}/>} {friendly.label}</span>}{took && <span className="answered-in">{took}</span>}{isAdmin && <span><Gauge size={13}/>{Math.round((payload.audit?.answer_confidence || payload.router_confidence || 0) * 100)}%</span>}{isAdmin && payload.audit?.token_usage && <span className="token-usage-pill" title={`Input ${payload.audit.token_usage.input_tokens || 0} · Output ${payload.audit.token_usage.output_tokens || 0} · ${payload.audit.token_usage.llm_calls || 0} Azure LLM call(s)`}><Cpu size={12}/>{Number(payload.audit.token_usage.total_tokens || 0).toLocaleString()} tokens</span>}</div>}
        {!isUser && isAdmin && payload && !['CHAT', 'GUARDRAIL'].includes(payload.route) && <div className="confidence-strip"><span>Route {Math.round((payload.router_confidence||0)*100)}%</span><span>Faithfulness {payload.audit?.evaluation?.faithfulness != null ? `${Math.round(payload.audit.evaluation.faithfulness*100)}%` : 'n/a'}</span><span>Relevance {payload.audit?.evaluation?.answer_relevance != null ? `${Math.round(payload.audit.evaluation.answer_relevance*100)}%` : 'n/a'}</span><span>Numeric {payload.audit?.numeric_verification?.verified ? 'PASS' : 'REVIEW'}</span><span>Citations {payload.audit?.citation_verification?.verified ? 'PASS' : 'REVIEW'}</span></div>}
        {message.draft && <div className="message-meta draft-meta" role="status"><Bot size={13}/> Draft · verifying numbers and citations</div>}
        {message.draft && message.restatement && <p className="draft-restatement">{message.restatement}</p>}
        <div className={`message-bubble${message.draft ? ' is-draft' : ''}${message.draft && !message.content ? ' is-empty' : ''}`} aria-busy={message.draft ? 'true' : undefined}>{headline && <div className="answer-headline"><RichAnswer content={headline} titles={sourceTitles(payload)}/></div>}{headline && !message.draft && <AnswerCards payload={payload}/>}{(rest || !headline) && <RichAnswer content={headline ? rest : message.content} plain={isUser} titles={sourceTitles(payload)}/>}{!headline && !message.draft && <AnswerCards payload={payload}/>}{!isUser && !message.draft && <DocumentQuote payload={payload}/>}{payload?.financial_report&&<FinancialResearchReport report={payload.financial_report} showConclusion={false} externalSource={publicSourceUrl} onSource={e=>openDocument(e.documentId,e.page).catch(()=>{})}/>}{message.chart && <GeneratedChart chart={message.chart}/>}
        {payload?.board_choices?.length>0&&<div className="board-issuer-choices">{payload.board_choices.map(choice=><button key={choice.label} onClick={()=>onBoardChoice?.(choice.prompt)}>{choice.label}</button>)}</div>}
        {payload?.board_run_choices?.length>0&&<div className="board-issuer-choices">{payload.board_run_choices.map(choice=><button key={choice.run_id} onClick={()=>onOpenBoard?.(choice.run_id)}>{choice.title} ({choice.status})</button>)}</div>}
        {payload?.board_run && <button className="board-chat-link" onClick={()=>onOpenBoard?.(payload.board_run)}>Open Investment Board strategy</button>}
        {message.payload?.artifact && <FinArtifact artifact={message.payload.artifact} onPin={onPinArtifact}/>}</div>
        {!isUser && figures.length > 0 && <div className="answer-figures">{figures.map((figure, i) => <div className="answer-figure" key={`${figure.label}-${i}`}><span>{figure.label}{figure.entity ? ` · ${figure.entity}` : ''}</span><strong>{figure.value}</strong>{figure.period && <small>{figure.period}</small>}</div>)}</div>}
        {!isUser&&!message.draft&&chips.length>0&&<div className="source-chips" aria-label="Sources"><span>Sources</span>{chips.map(c=>c.url?<a key={c.id} href={c.url} target="_blank" rel="noopener noreferrer" title={c.title}><b>{c.id}</b>{c.title}</a>:<button key={c.id} type="button" title={c.title} onClick={()=>onInspect?.(payload)}><b>{c.id}</b>{c.title}</button>)}</div>}
        {!isUser&&!message.draft&&<div className="answer-toolbar">
          {card&&<button type="button" className="mv31-sources" onClick={()=>onInspect?.(payload)} aria-label={`Sources · ${card.total}: ${card.title}${card.page != null ? `, page ${card.page}` : ''}. Show all sources`}><FileText size={16} aria-hidden="true"/> Sources · {card.total}</button>}
          <button className="icon-btn" onClick={copy} aria-label="Copy answer" title="Copy answer">{copyStatus==='Copied'?<Check size={16}/>:<Copy size={16}/>}</button>{copyStatus&&<span role="status" className="toolbar-status">{copyStatus}</span>}
          {payload && payload.route !== 'CHAT' && (payload.route === 'GUARDRAIL' || (payload.citations || []).length > 0 || isAdmin) && <button onClick={() => onInspect(payload)}><PanelRight size={15}/> {payload.route === 'GUARDRAIL' ? 'Guardrail details' : <><span className="mv3-desk-label">View evidence</span><span className="mv3-mob-label">Evidence</span></>}</button>}
          {hasHow&&<button type="button" className="mv3-how-btn" aria-expanded={howOpen} onClick={()=>setHowOpen(v=>!v)}><Sparkles size={15} aria-hidden="true"/> <span>How I worked it out</span></button>}
          {message.retry_query&&onRetry&&<button onClick={()=>onRetry(message.retry_query)}><RefreshCw size={15}/> Retry</button>}
          {payload?.handoff && <span className="handoff-chip">Expert review · {payload.handoff.reference_id}</span>}
        </div>}
        {!isUser&&!message.draft&&<HowWorked steps={howSteps} open={howOpen} onToggle={setHowOpen}/>}
        {!isUser&&!message.draft&&<FollowupChips payload={payload} onAsk={onBoardChoice}/>}
        {!isUser&&!message.draft&&payload&&payload.route!=='GUARDRAIL'&&<p className="ai-disclaimer">{DISCLAIMER}</p>}
      </div>
    </div>
  );
}

