import { useCallback, useEffect, useRef, useState } from 'react';
import { AlertTriangle, Check, CircleStop, Loader2, RotateCcw, Trash2, Users } from 'lucide-react';
import { getPageJob, stopPageJob } from '../../services/api';
import { currentLine, elapsed, streamed, terminal } from './pageData.mjs';

/** Start a background page job and poll it every second until it ends (cards fill as agents finish). */
export function usePageJob() {
  const [job, setJob] = useState(null);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const last = useRef(null);
  const timer = useRef(null);
  const live = useRef(true);
  useEffect(() => () => { live.current = false; clearTimeout(timer.current); }, []);
  const poll = useCallback(async id => {
    try {
      const next = await getPageJob(id);
      if (!live.current) return;
      setJob(next);
      if (terminal(next.status)) { setBusy(false); return; }
    } catch (e) {
      if (!live.current) return;
      setError(e.status === 404 ? 'This result has expired. Run it again.' : 'Lost the connection while working. Press Retry.');
      setBusy(false);
      return;
    }
    timer.current = setTimeout(() => poll(id), 1000);
  }, []);
  const start = useCallback(async starter => {
    clearTimeout(timer.current);
    last.current = starter;
    setError(''); setBusy(true); setJob(null);
    try {
      const first = await starter();
      if (!live.current) return;
      setJob(first);
      timer.current = setTimeout(() => poll(first.job_id), 700);
    } catch (e) { setError(e.message || 'Could not start.'); setBusy(false); }
  }, [poll]);
  const stop = useCallback(async () => {
    if (!job?.job_id) return;
    try { setJob(await stopPageJob(job.job_id)); } catch { /* the next poll shows the state */ }
  }, [job]);
  const retry = useCallback(() => last.current && start(last.current), [start]);
  const reset = useCallback(() => { clearTimeout(timer.current); setJob(null); setError(''); setBusy(false); }, []);
  // Open a stored result from history instantly (no new run).
  const show = useCallback(stored => { clearTimeout(timer.current); setError(''); setBusy(false);
    setJob({ job_id: null, status: 'completed', stored: true, history_id: stored.id, created_at: stored.created_at, elapsed_s: stored.result?.elapsed_s,
      sections: stored.result?.sections || {}, errors: stored.result?.errors || {}, agents: stored.result?.agents || [], steps: stored.result?.steps || [] }); }, []);
  return { job, busy, error, start, stop, retry, reset, show, sections: job?.sections || {}, errors: job?.errors || {} };
}

/** Live status from the agent actually working, a progress bar and timer after 5 s, Stop for long runs. */
export function WorkingStatus({ job, busy, onStop, expected = 20 }) {
  const [now, setNow] = useState(0);
  useEffect(() => {
    if (!busy) return undefined;
    const t = setInterval(() => setNow(x => x + 1), 1000);
    return () => clearInterval(t);
  }, [busy]);
  if (!job && !busy) return null;
  const secs = job?.elapsed_s ?? now;
  const steps = job?.steps || [];
  const width = busy ? Math.min(95, Math.round((secs / expected) * 100)) : 100;
  return <section className="pg-working" aria-live="polite" aria-busy={busy}>
    <div className="pg-working-head">
      {busy ? <Loader2 size={16} className="pg-spin" aria-hidden="true"/> : <Check size={16} aria-hidden="true"/>}
      <strong>{busy ? currentLine(job) || 'Starting…' : job?.status === 'stopped' ? 'Stopped' : job?.status === 'failed' ? currentLine(job) : 'Done'}</strong>
      {secs > 5 && <span className="pg-timer">{elapsed(secs)}</span>}
      {busy && onStop && (job?.status === 'queued' || secs > 5) && <button type="button" className="pg-btn ghost" onClick={onStop}><CircleStop size={15}/> {job?.status === 'queued' ? 'Cancel' : 'Stop'}</button>}
    </div>
    {job?.status === 'queued' && job?.queue && <p className="pg-note">One heavy job runs at a time to keep FinDoc fast for everyone; yours starts automatically.</p>}
    {busy && secs > 5 && job?.status !== 'queued' && <div className="pg-progress" role="progressbar" aria-valuemin={0} aria-valuemax={100} aria-valuenow={width} aria-label="Progress"><i style={{ width: `${width}%` }}/></div>}
    {steps.length > 0 && <ol className="pg-steps">{steps.map((s, i) => <li key={i} className={s.state}>
      {s.state === 'running' ? <Loader2 size={13} className="pg-spin" aria-hidden="true"/> : s.state === 'failed' ? <AlertTriangle size={13} aria-hidden="true"/> : <Check size={13} aria-hidden="true"/>}
      <span><b>{s.agent_name}</b> {s.text}</span></li>)}</ol>}
  </section>;
}

/** A placeholder shaped like the card that will replace it. */
export function Skeleton({ kind = 'card', rows = 3, label }) {
  return <div className={`pg-skel pg-skel-${kind}`} aria-hidden="true" data-label={label}>
    {kind === 'chart' ? <div className="pg-skel-chart"/> : Array.from({ length: rows }, (_, i) => <div key={i} className="pg-skel-line" style={{ width: `${92 - i * 14}%` }}/>)}
  </div>;
}

/** A friendly per-card error with Retry; never an endless spinner. */
export function CardError({ reason, onRetry }) {
  return <div className="pg-card-error" role="alert"><AlertTriangle size={16} aria-hidden="true"/><span>{reason || 'This part could not be loaded.'}</span>
    {onRetry && <button type="button" className="pg-btn ghost" onClick={onRetry}><RotateCcw size={14}/> Retry</button>}</div>;
}

/** Text that appears word by word the first time it is shown. */
export function StreamText({ text, as: Tag = 'p', className }) {
  const [n, setN] = useState(0);
  const words = String(text || '').split(/\s+/).length;
  useEffect(() => {
    setN(0);
    if (!text) return undefined;
    const reduce = typeof window !== 'undefined' && window.matchMedia?.('(prefers-reduced-motion: reduce)').matches;
    if (reduce) { setN(words); return undefined; }
    const t = setInterval(() => setN(x => (x >= words ? (clearInterval(t), x) : x + 1)), 28);
    return () => clearInterval(t);
  }, [text, words]);
  return <Tag className={className} aria-label={text}><span aria-hidden="true">{n >= words ? text : streamed(text, n)}</span></Tag>;
}

/** "Done by these agents" with the agents that actually ran. */
export function AgentsCard({ agents = [], note }) {
  if (!agents.length) return null;
  return <section className="pg-card pg-agents" aria-label="Who worked on this">
    <div className="pg-card-head"><h2><Users size={16} aria-hidden="true"/> Done by these agents</h2>{note && <span className="pg-meta">{note}</span>}</div>
    <div className="pg-chips">{agents.map(a => <span key={a.id || a.name} className="pg-chip static">{a.name}</span>)}</div>
  </section>;
}

export function Card({ title, meta, children, className = '', action }) {
  return <section className={`pg-card ${className}`}>
    {(title || meta || action) && <div className="pg-card-head">{title && <h2>{title}</h2>}{meta && <span className="pg-meta">{meta}</span>}{action}</div>}
    {children}
  </section>;
}

/** A small SVG sparkline (no axes), coloured by direction with a text label beside it in the parent. */
export function Sparkline({ points = [], width = 120, height = 36, up = true }) {
  const vals = points.map(p => Number(p.value ?? p)).filter(Number.isFinite);
  if (vals.length < 2) return null;
  const lo = Math.min(...vals), hi = Math.max(...vals), span = hi - lo || 1;
  const d = vals.map((v, i) => `${(i / (vals.length - 1)) * width},${height - 3 - ((v - lo) / span) * (height - 6)}`).join(' ');
  return <svg className={`pg-spark ${up ? 'up' : 'down'}`} width={width} height={height} viewBox={`0 0 ${width} ${height}`} aria-hidden="true">
    <polyline points={d} fill="none" strokeWidth="2" strokeLinejoin="round" strokeLinecap="round"/></svg>;
}

export function SourceChip({ source, onOpen }) {
  if (!source) return null;
  const label = source.label || 'Source';
  if (source.document_id && source.page && onOpen) {
    return <button type="button" className="pg-src" onClick={() => onOpen(source.document_id, source.page)}>{label}</button>;
  }
  if (source.url) return <a className="pg-src" href={source.url} target="_blank" rel="noreferrer">{label}</a>;
  return <span className="pg-src">{label}</span>;
}


/** History list like the Board's run history: newest first, Open / Refresh / Delete. */
export function HistoryList({ title, items, empty, onOpen, onRefresh, refreshLabel = 'Refresh', onDelete, describe, activeId }) {
  return <section className="pg-card pg-history" aria-label={title}>
    <div className="pg-card-head"><h2>{title}</h2><span className="pg-meta">{items?.length || 0} saved</span></div>
    {!items?.length ? <p className="pg-note">{empty}</p> : <ul className="pg-history-list">{items.map(it => <li key={it.id || it.name} className={activeId && activeId === it.id ? 'on' : ''}>
      <button type="button" className="pg-history-open" onClick={() => onOpen(it)} title={it.title || it.name}>
        <strong>{it.title || it.name}</strong><span>{describe ? describe(it) : ''}</span></button>
      <div className="pg-history-actions">
        {onRefresh && <button type="button" className="pg-btn ghost small" onClick={() => onRefresh(it)}>{refreshLabel}</button>}
        {onDelete && <button type="button" className="pg-icon-btn" aria-label={'Delete ' + (it.title || it.name)} onClick={() => onDelete(it)}><Trash2 size={14}/></button>}
      </div></li>)}</ul>}
  </section>;
}

export const when = iso => { try { const d = new Date(iso); return d.toLocaleString('en-IN', { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' }); } catch { return ''; } };
