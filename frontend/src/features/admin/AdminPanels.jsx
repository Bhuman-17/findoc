import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  Activity, BarChart3, BookOpen, Bot, BrainCircuit, Building2, CheckCircle2, ChevronRight,
  CircleDollarSign, Clock3, Cpu, Database, FileSearch, FileText, Gauge, History, LogIn, LogOut,
  MessageSquarePlus, PanelRight, Paperclip, RefreshCw, Search, Send, ShieldAlert, ShieldCheck, Sparkles, Mic, MicOff, Headphones, VolumeX, Sun, Moon, Monitor,
  Table2, Trash2, TrendingUp, Upload, UserRound, Workflow, X, Zap, GitCompareArrows, FileDown, ClipboardCheck, Network, Calculator, Layers3
} from 'lucide-react';
import {
  Bar, BarChart, CartesianGrid, Cell, Line, LineChart, ResponsiveContainer, Tooltip,
  XAxis, YAxis
} from 'recharts';


export function QualityLab({ data, health, mcpStatus, operations, onClose }) {
  const full = data?.latest_full_report || {};
  const targets = data?.targets || {};
  const metricRows = [
    ['Routing accuracy', data?.routing?.value, targets.routing_accuracy],
    ['Retrieval Hit@5', full?.retrieval_hit_at_5?.value, targets.retrieval_hit_at_5],
    ['Numerical correctness', full?.numerical_correctness?.value, targets.numerical_correctness],
    ['Faithfulness', full?.faithfulness?.value, targets.faithfulness],
    ['Answer relevance', full?.answer_relevance?.value, targets.answer_relevance],
    ['Citation completeness', full?.citation_completeness?.value, targets.citation_completeness],
  ];
  return <div className="modal-backdrop" onMouseDown={onClose}>
    <div className="quality-modal" onMouseDown={e=>e.stopPropagation()}>
      <button className="modal-close" onClick={onClose}><X size={18}/></button>
      <div className="quality-title"><Activity size={22}/><div><span>COURSE 3 · QUALITY & EVALUATION</span><h2>FinDoc Evaluation Lab</h2><p>Langfuse dataset, SLOs, RAG quality and production-readiness checks.</p></div></div>
      <div className="quality-summary">
        <div><small>Golden dataset</small><strong>{data?.dataset?.name || 'findoc_financial_eval'}</strong><span>{data?.dataset?.items || 0} test cases</span></div>
        <div><small>LlamaParse</small><strong>{health?.llamaparse ? 'Agentic Ready' : 'Not ready'}</strong><span>{health?.vector_rows || 0} indexed passages</span></div>
        <div><small>Market data tools</small><strong>{mcpStatus?.fx_live ? 'Live' : 'Check required'}</strong><span>{mcpStatus?.provider || 'Frankfurter v2'}</span></div>
      </div>
      <div className="quality-grid">{metricRows.map(([name,value,target]) => {
        const available = typeof value === 'number';
        const passed = available && typeof target === 'number' ? value >= target : null;
        return <div className={`quality-metric ${passed===true?'pass':passed===false?'fail':''}`} key={name}>
          <div><span>{name}</span>{passed===true?<CheckCircle2 size={15}/>:<Gauge size={15}/>}</div>
          <strong>{available ? `${Math.round(value*100)}%` : 'Not run'}</strong>
          <small>Target {typeof target === 'number' ? `${Math.round(target*100)}%` : '—'}</small>
        </div>;
      })}</div>
      <div className="ops-strip"><div><small>Queries</small><strong>{operations?.queries ?? 0}</strong></div><div><small>LLM tokens</small><strong>{Number(operations?.total_tokens || 0).toLocaleString()}</strong><span>{Number(operations?.input_tokens || 0).toLocaleString()} in · {Number(operations?.output_tokens || 0).toLocaleString()} out</span></div><div><small>Avg latency</small><strong>{operations?.avg_latency_ms ?? 0} ms</strong></div><div><small>P95 latency</small><strong>{operations?.p95_latency_ms ?? 0} ms</strong></div><div><small>Handoffs</small><strong>{operations?.handoffs ?? 0}</strong></div></div><div className="quality-note"><ShieldCheck size={17}/><div><strong>Demo tip</strong><p>Run <code>RUN_EVALUATION.bat</code> before the viva to populate all six metrics. The operational strip above is generated from live query audit records.</p></div></div>
      {operations?.cache && <div className="ops-strip" aria-label="Cache operations">
        <div><small>Redis hits / misses</small><strong>{operations.cache.hits || 0} / {operations.cache.misses || 0}</strong></div>
        <div><small>Redis hit rate</small><strong>{typeof operations.cache.hit_rate === 'number' ? `${Math.round(operations.cache.hit_rate * 100)}%` : 'No requests'}</strong></div>
        <div><small>Research calls avoided</small><strong>{operations.cache.provider_calls_avoided || 0}</strong></div>
        <div><small>Cache failures</small><strong>{operations.cache.failures || 0}</strong><span>Existing services continue on outage</span></div>
        <div><small>Measurement scope</small><span>This process since startup. Costs and saved tokens are not inferred.</span></div>
      </div>}
    </div>
  </div>;
}


const REVIEW_STATUSES=[['open','Open'],['reviewing','Reviewing'],['resolved','Resolved'],['escalated','Escalated']];
const rowText=r=>Object.entries(r||{}).map(([k,v])=>`${k}=${v}`).join(', ');

function ReviewCase({ r, onUpdate }) {
  const [status,setStatus]=useState(r.status||'open');
  const [note,setNote]=useState(r.note||'');
  const [state,setState]=useState('');
  useEffect(()=>{setStatus(r.status||'open');setNote(r.note||'');},[r.reference_id,r.status,r.note]);
  const save=async()=>{setState('Saving…');try{await onUpdate(r.reference_id,status,note);setState('Saved');}catch(e){setState('Could not save: '+(e?.message||'error'));}};
  return <div className="review-case">
    <div className="review-case-head"><strong>{r.reference_id}</strong><span>{r.created_at?new Date(r.created_at).toLocaleString():''} · user {r.user} · {r.status}</span>
      <b className={`mv3-status mv3-status-${r.status||'open'}`}>{(REVIEW_STATUSES.find(([v])=>v===(r.status||'open'))||[null,r.status])[1]}</b></div>
    <p className="review-case-q">{r.query}</p>
    <p><b>Reason:</b> {r.reason}</p>
    {r.flagged_rows?.length>0&&<div><b>Flagged rows</b><ul>{r.flagged_rows.map((row,i)=><li key={i}>{rowText(row)}</li>)}</ul></div>}
    {r.policy_pages?.length>0&&<div><b>Policy pages cited</b><ul>{r.policy_pages.map(p=><li key={p}>{p}</li>)}</ul></div>}
    <div className="review-case-actions">
      <select aria-label={`Status for ${r.reference_id}`} value={status} onChange={e=>setStatus(e.target.value)}>{REVIEW_STATUSES.map(([v,l])=><option key={v} value={v}>{l}</option>)}</select>
      <textarea aria-label={`Note for ${r.reference_id}`} maxLength={2000} rows={2} placeholder="Note for the analyst" value={note} onChange={e=>setNote(e.target.value)}/>
      <button type="button" onClick={save}>Save</button>{state&&<small role="status">{state}</small>}
    </div>
    {r.updated_at&&<small>Last updated {new Date(r.updated_at).toLocaleString()}</small>}
  </div>;
}

// Mobile v3 (design ReviewQueue.dc.html): status filter chips on phones. Desktop shows every case, as before.
const reviewStatus = r => r.status || 'open';
export function ReviewCenter({ items, onClose, onUpdate }) {
  const phone = typeof window !== 'undefined' && Boolean(window.matchMedia?.('(max-width: 768px)').matches);
  const [filter,setFilter]=useState(()=>phone && items.some(r=>reviewStatus(r)==='open') ? 'open' : null);
  const counts = Object.fromEntries(REVIEW_STATUSES.map(([v])=>[v, items.filter(r=>reviewStatus(r)===v).length]));
  const shown = filter ? items.filter(r=>reviewStatus(r)===filter) : items;
  return <div className="modal-backdrop"><div className="quality-modal wide"><button className="modal-close" onClick={onClose}><X size={18}/></button><div className="quality-title"><ClipboardCheck size={22}/><div><span>HUMAN-IN-THE-LOOP</span><h2>Human Review Center</h2><p>All human-review cases (Reviewer and Admin only). Users are shown as a hashed id. Set a status and leave a note; the analyst sees both on their answer.</p></div></div>
    <div className="mv3-review-filters" role="group" aria-label="Filter by status">
      <button type="button" aria-pressed={filter===null} onClick={()=>setFilter(null)}>All · {items.length}</button>
      {REVIEW_STATUSES.map(([v,l])=><button type="button" key={v} aria-pressed={filter===v} onClick={()=>setFilter(v)}>{l}{counts[v] ? ` · ${counts[v]}` : ''}</button>)}
    </div>
    <div className="review-list">{items.length===0?<div className="empty-panel">No review cases yet.</div>:shown.length===0?<div className="empty-panel">No cases with this status.</div>:shown.map(r=><ReviewCase key={r.reference_id} r={r} onUpdate={onUpdate}/>)}</div>
    <p className="mv3-review-note">Users appear as a hashed id. Your note is shown to the analyst.</p></div></div>;
}

export function ReviewStatusBox({ handoff, getStatus }) {
  const [live,setLive]=useState(null);
  useEffect(()=>{let gone=false;if(handoff?.reference_id&&getStatus)getStatus(handoff.reference_id).then(v=>{if(!gone)setLive(v);}).catch(()=>{});return()=>{gone=true;};},[handoff?.reference_id,getStatus]);
  const label=(REVIEW_STATUSES.find(([v])=>v===live?.status)||[null,null])[1];
  return <div className="review-box"><UserRound size={18}/><div><strong>Human review opened</strong><span>{handoff.reference_id}</span><p>{handoff.reason}</p>{label&&<p><b>Status:</b> {label}</p>}{live?.note&&<p><b>Reviewer note:</b> {live.note}</p>}</div></div>;
}
