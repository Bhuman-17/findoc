import { useCallback, useEffect, useRef, useState } from 'react';
import { Check, FileText, FolderOpen, MessageSquarePlus, Upload, X, AlertTriangle } from 'lucide-react';
import { cancelIngestion, startDocumentFromUrl, startDocumentUpload, waitForIngestionJob } from '../../services/api';
import { ACCEPT_ATTR, LIMIT_NOTE, STEPS, STEP_HELP, checkFile, estimateText, percentOf, plainStatus, plainError, stepOf } from './uploadSteps.mjs';

// "Add a document" (design v2, Part 0.2): drag-and-drop or choose several files; each shows
// Uploading -> Reading pages -> Finding tables -> Ready, or the reason in plain words.
// Uses the existing upload/ingest API, so files stay private to the signed-in owner.
export default function AddDocumentDialog({ initialFiles = [], onClose, onAsk, onOpenReports, onUploaded }) {
  const [items, setItems] = useState([]);
  const [dragging, setDragging] = useState(false);
  const [link, setLink] = useState('');
  const input = useRef(null);
  const started = useRef(new Set());
  const dialog = useRef(null);

  const update = useCallback((id, patch) => setItems(list => list.map(it => (it.id === id ? { ...it, ...patch } : it))), []);

  const add = useCallback(files => {
    const next = [...files].map((file, i) => ({ id: `${Date.now()}-${i}-${file.name}`, file, job: null, error: checkFile(file), documentId: null }));
    setItems(list => [...list, ...next]);
  }, []);

  // A pasted https:// link to a PDF is fetched by the server and processed like an upload (P3.3).
  const addLink = useCallback(raw => {
    const url = String(raw || '').trim();
    const ok = /^https:\/\/[^\s]+$/i.test(url);
    const name = ok ? decodeURIComponent(url.split(/[?#]/)[0].split('/').pop() || 'linked-report.pdf') : url;
    setItems(list => [...list, { id: `${Date.now()}-link`, url, name, file: null, job: null, documentId: null,
      error: ok ? null : 'Paste a public https:// link to a PDF.' }]);
    setLink('');
  }, []);

  useEffect(() => { if (initialFiles.length) add(initialFiles); }, []); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { dialog.current?.focus(); }, []);

  // Upload one file at a time, in the order they were added.
  useEffect(() => {
    const busy = items.some(it => started.current.has(it.id) && !it.error && stepOf(it.job) >= 0 && stepOf(it.job) < 3);
    const next = items.find(it => !started.current.has(it.id) && !it.error);
    if (busy || !next) return;
    started.current.add(next.id);
    (async () => {
      update(next.id, { job: { status: 'queued', stage: 'uploaded', progress: 3 } });
      try {
        const job = next.url ? await startDocumentFromUrl(next.url) : await startDocumentUpload(next.file);
        update(next.id, { job });
        const done = await waitForIngestionJob(job.job_id, progress => update(next.id, { job: progress }));
        const documentId = done?.result?.document_uid || done?.result?.document_id || null;
        update(next.id, { job: done, documentId });
        onUploaded?.(documentId);
      } catch (err) {
        update(next.id, { error: plainError(err?.message), job: { status: 'failed', stage: 'failed' } });
      }
    })();
  }, [items, update, onUploaded]);

  const working = items.some(it => !it.error && stepOf(it.job) >= 0 && stepOf(it.job) < 3 && started.current.has(it.id));
  const drop = e => { e.preventDefault(); setDragging(false); if (e.dataTransfer?.files?.length) add(e.dataTransfer.files); };

  return <div className="modal-backdrop" onMouseDown={() => !working && onClose()}>
    <div className="add-doc-dialog" role="dialog" aria-modal="true" aria-labelledby="add-doc-title" tabIndex={-1} ref={dialog}
      onMouseDown={e => e.stopPropagation()} onKeyDown={e => { if (e.key === 'Escape' && !working) onClose(); }}>
      <div className="add-doc-head"><h2 id="add-doc-title">Add a document</h2>
        <button className="icon-btn" aria-label="Close" onClick={onClose}><X size={18}/></button></div>
      <div className={`add-doc-drop${dragging ? ' dragging' : ''}`} onDragOver={e => { e.preventDefault(); setDragging(true); }}
        onDragLeave={() => setDragging(false)} onDrop={drop}>
        <Upload size={26} aria-hidden="true"/>
        <div><strong>Drop annual reports, results or statements here</strong>
          <span>{LIMIT_NOTE} Word, Excel, CSV and PNG/JPG images work too. Only you can see your documents.</span>
          <details className="add-doc-help"><summary>What happens to my file?</summary>{STEP_HELP}</details></div>
        <button className="add-doc-choose" onClick={() => input.current?.click()}>Choose files</button>
        <input ref={input} type="file" hidden multiple accept={ACCEPT_ATTR} onChange={e => { if (e.target.files?.length) add(e.target.files); e.target.value = ''; }}/>
      </div>
      <form className="add-doc-link" onSubmit={e => { e.preventDefault(); if (link.trim()) addLink(link); }}>
        <label htmlFor="add-doc-url">Or paste a link to a PDF report</label>
        <div><input id="add-doc-url" type="url" inputMode="url" placeholder="https://www.company.com/annual-report.pdf" value={link} onChange={e => setLink(e.target.value)}/>
          <button type="submit" disabled={!link.trim()}>Add link</button></div>
      </form>
      {items.length > 0 && <ul className="add-doc-list" aria-live="polite">
        {items.map(it => {
          const step = it.error ? -1 : stepOf(it.job);
          return <li key={it.id} className={step < 0 ? 'failed' : step === 3 ? 'ready' : ''}>
            <div className="add-doc-file"><FileText size={18} aria-hidden="true"/><strong title={it.file?.name || it.name}>{it.file?.name || it.name}</strong>
              <span>{step < 0 ? 'Not added' : step === 3 ? 'Ready' : started.current.has(it.id) ? `${percentOf(it.job)}%` : 'Waiting'}</span></div>
            {step < 0 ? <p className="add-doc-error" role="alert"><AlertTriangle size={14} aria-hidden="true"/>{it.error}</p> : <>
              <div className="add-doc-bar" role="progressbar" aria-valuemin={0} aria-valuemax={100} aria-valuenow={percentOf(it.job)} aria-label={`${it.file?.name || it.name} progress`}>
                <i style={{ width: `${started.current.has(it.id) ? percentOf(it.job) : 0}%` }}/></div>
              <ol className="add-doc-steps">{STEPS.map((label, i) => <li key={label} className={i < step || step === 3 ? 'done' : i === step && started.current.has(it.id) ? 'now' : ''}>
                {(i < step || step === 3) ? <Check size={13} aria-hidden="true"/> : <span className="dot" aria-hidden="true"/>}{label}</li>)}</ol>
              {it.job?.status === 'queued' && it.job?.job_id && <button type="button" className="add-doc-cancel" onClick={() => cancelIngestion(it.job.job_id).then(j => update(it.id, { job: j, error: 'Cancelled before it started.' })).catch(() => {})}>Cancel</button>}
              {step < 3 && <p className="add-doc-eta">{started.current.has(it.id) && plainStatus(it.job) ? `${plainStatus(it.job)} ` : ''}{estimateText(it.file, it.job)}</p>}
            </>}
            {step === 3 && it.documentId && <div className="add-doc-actions">
              <button className="primary" onClick={() => onAsk(it.documentId)}><MessageSquarePlus size={15}/> Ask about this report</button>
              <button onClick={() => onOpenReports(it.documentId)}><FolderOpen size={15}/> Open in My reports</button>
            </div>}
          </li>;
        })}
      </ul>}
    </div>
  </div>;
}
