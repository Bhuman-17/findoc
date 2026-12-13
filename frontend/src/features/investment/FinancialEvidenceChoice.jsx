import {useState} from 'react';
import './InvestmentBoard.css';

export default function FinancialEvidenceChoice({board,documents=[],onStarted}) {
  const pending=board.pendingEvidence;
  const [selected,setSelected]=useState({});
  if(!pending)return null;
  const finish=async promise=>{const run=await promise;if(run?.run_id)onStarted?.(run)};
  const busy=board.evidenceBusy,prefs=pending.request.market_preferences;
  return <section className="financial-evidence-choice" aria-label="Financial evidence choice" aria-live="polite">
    <h3>Financial statements are missing</h3>
    <p>Your request is kept: <strong>{pending.request.objective}</strong></p>
    <p>{prefs.investment_amount!=null?`INR ${prefs.investment_amount.toLocaleString()} / `:''}{prefs.horizon_months} months. Your company choices and holdings will carry through.</p>
    <ul>{pending.check.missing.map(c=><li key={c.symbol}><strong>{c.name}</strong>: {c.reason}{c.http_status?` (source HTTP ${c.http_status})`:''}</li>)}</ul>
    <p>Would you like to upload a matching financial report? Without it, we can describe available price history and historical illustrations, with no company financial recommendation.</p>
    {pending.stage==='upload'&&pending.check.missing.map(c=><fieldset key={c.symbol}><legend>Report for {c.name}</legend>
      {pending.job?.symbol===c.symbol?<button disabled={busy} onClick={()=>finish(board.uploadEvidence(c.symbol,null))}>Check saved upload and continue</button>:<>
        <label>Upload financial report<input aria-label={`Upload report for ${c.symbol}`} type="file" accept=".pdf,.txt,.md,.csv,.xlsx,.xls,.docx" disabled={busy} onChange={e=>{const file=e.target.files?.[0];if(file)finish(board.uploadEvidence(c.symbol,file));e.target.value=''}}/></label>
        <label>Or choose an uploaded report<select aria-label={`Existing report for ${c.symbol}`} disabled={busy} value={selected[c.symbol]||''} onChange={e=>setSelected({...selected,[c.symbol]:e.target.value})}><option value="">Select report</option>{documents.filter(d=>d.kind!=='policy'&&!/educational policy/i.test(d.company_name||'')).map(d=><option key={d.document_id} value={d.document_id}>{d.display_name || `${d.company_name} / ${d.filename}`}</option>)}</select></label>
        <button disabled={busy||!selected[c.symbol]} onClick={()=>finish(board.uploadEvidence(c.symbol,null,selected[c.symbol]))}>Use report for {c.name}</button>
      </>}
    </fieldset>)}
    {pending.progress&&<p role="status">{pending.progress}</p>}{busy&&<p role="status">Checking evidence. No new investment evaluation has started yet.</p>}
    {board.error&&<p role="alert">{board.error}</p>}
    <div className="evidence-actions"><button disabled={busy} onClick={()=>board.chooseEvidence('upload')}>Yes, upload a report</button><button disabled={busy} onClick={()=>finish(board.chooseEvidence('price_only'))}>No, use price history only</button><button disabled={busy} onClick={()=>finish(board.chooseEvidence('retry'))}>Retry public evidence</button><button disabled={busy} onClick={()=>board.chooseEvidence('cancel')}>Cancel request</button></div>
  </section>;
}
