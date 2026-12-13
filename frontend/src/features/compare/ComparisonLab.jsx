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


import { formatMetricValue } from '../shared/financeUI';
export function ComparisonLab({ documents, data, onCompare, onClose, loading, onUpload }) {
  const [left,setLeft]=useState(documents[0]?.document_id||'');
  const [right,setRight]=useState(documents[1]?.document_id||'');
  const [uploadingSide,setUploadingSide]=useState('');
  const [uploadMessage,setUploadMessage]=useState('');
  const leftUploadRef=useRef(null); const rightUploadRef=useRef(null);
  const dialogRef=useRef(null);
  useEffect(()=>{
    const previous=document.activeElement;
    dialogRef.current?.querySelector('button')?.focus();
    return ()=>previous?.focus?.();
  },[]);
  function dialogKeys(e){
    if(e.key==='Escape'){e.stopPropagation();onClose();return;}
    if(e.key!=='Tab')return;
    const controls=[...dialogRef.current.querySelectorAll('button:not(:disabled),select:not(:disabled),a[href],input:not([type="file"]):not(:disabled)')].filter(el=>el.getClientRects().length);
    const first=controls[0],last=controls.at(-1);
    if(e.shiftKey&&document.activeElement===first){e.preventDefault();last?.focus();}
    else if(!e.shiftKey&&document.activeElement===last){e.preventDefault();first?.focus();}
  }
  const invalid=!left||!right||left===right;
  const ingest = async (file, side) => {
    if (!file || uploadingSide || loading) return;
    setUploadingSide(side); setUploadMessage(`Uploading report ${side === 'left' ? 'A' : 'B'}…`);
    try {
      const id = await onUpload(file, progress => setUploadMessage(progress?.message || 'Building financial intelligence workspace…'));
      if (side === 'left') setLeft(id); else setRight(id);
      setUploadMessage('Report ready. Select or upload the other report, then Auto Compare.');
    } catch (err) {
      setUploadMessage(`Upload failed: ${err.message || 'Document ingestion failed'}`);
    } finally { setUploadingSide(''); }
  };
  return <div className="modal-backdrop"><div className="quality-modal wide" ref={dialogRef} role="dialog" aria-modal="true" aria-labelledby="comparison-lab-title" onKeyDown={dialogKeys}><button className="modal-close" aria-label="Close comparison" onClick={onClose}><X size={18}/></button><div className="quality-title"><GitCompareArrows size={22}/><div><span>PEER / COMPANY COMPARISON</span><h2 id="comparison-lab-title">Financial Comparison Lab</h2><p>Select any two reports already in the knowledge base, or upload two new reports directly here. FinDoc aligns periods, metrics, definitions and evidence before generating insights.</p></div></div><div className="compare-controls"><div className="compare-picker"><select aria-label="Comparison report A" value={left} onChange={e=>setLeft(e.target.value)}><option value="">Choose report A</option>{documents.map(d=><option key={d.document_id} value={d.document_id}>{d.company_name || d.filename}</option>)}</select><button disabled={!!uploadingSide||loading} onClick={()=>leftUploadRef.current?.click()}><Upload size={13}/>{uploadingSide==='left'?'Ingesting A…':'Upload report A'}</button></div><span>VS</span><div className="compare-picker"><select aria-label="Comparison report B" value={right} onChange={e=>setRight(e.target.value)}><option value="">Choose report B</option>{documents.map(d=><option key={d.document_id} value={d.document_id}>{d.company_name || d.filename}</option>)}</select><button disabled={!!uploadingSide||loading} onClick={()=>rightUploadRef.current?.click()}><Upload size={13}/>{uploadingSide==='right'?'Ingesting B…':'Upload report B'}</button></div><button className="auto-compare-btn" disabled={invalid||loading||!!uploadingSide} onClick={()=>onCompare(left,right)}>{loading?'Building comparison…':'Auto Compare'}</button></div>{uploadMessage&&<div className="compare-upload-status"><Clock3 size={13}/>{uploadMessage}</div>}{invalid&&<div className="compare-hint">Choose or upload two different reports.</div>}{data&&<><div className="compare-title"><strong>{data.left.company}</strong><span>vs</span><strong>{data.right.company}</strong></div><div className="quality-grid">{data.metrics.slice(0,8).map(m=><div className="quality-metric" key={m.metric}><span>{m.metric}</span><strong>{formatMetricValue(m.metric,m.left,m.left_unit,m.left_source_display)}</strong><small>vs {formatMetricValue(m.metric,m.right,m.right_unit,m.right_source_display)}{m.left_period||m.right_period?` · ${m.left_period||'—'} / ${m.right_period||'—'}`:''}{m.comparable===false?' · not directly comparable':''}</small></div>)}</div></>}<input ref={leftUploadRef} type="file" hidden accept=".pdf,.docx,.xlsx,.xls,.csv,.txt,.md,.png,.jpg,.jpeg,.webp" onChange={e=>{const f=e.target.files?.[0];e.target.value='';ingest(f,'left')}}/><input ref={rightUploadRef} type="file" hidden accept=".pdf,.docx,.xlsx,.xls,.csv,.txt,.md,.png,.jpg,.jpeg,.webp" onChange={e=>{const f=e.target.files?.[0];e.target.value='';ingest(f,'right')}}/></div></div>;
}



export default ComparisonLab;
