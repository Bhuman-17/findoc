import {useState} from 'react';
import {runPortfolioRisk, runStatementAnalysis} from '../../services/api';
import FinancialResearchReport, {publicSourceUrl} from '../investment/FinancialResearchReport';
import {useFin} from '../../fin/FinProvider';


/** One mounted workbench. Results remain in memory across views; Save uses owned chat history. */
export default function FinancialAnalytics({view,scopeMode,documents,selectedDocumentId,comparisonDocumentIds=[],onSaved,onResult,onSource,onSmartContext}) {
  const visible=['research','compare','portfolio'].includes(view);
  const [mode,setMode]=useState('statements');
  const [question,setQuestion]=useState('');
  const active=view==='portfolio'?'portfolio':view==='compare'?'statements':mode;
  const [weights,setWeights]=useState('');
  const [riskFree,setRiskFree]=useState('');
  const [docIds,setDocIds]=useState([]);
  const [results,setResults]=useState({});
  const [busy,setBusy]=useState(false);
  const [error,setError]=useState('');
  const {beginFinOperation,finishFinOperation}=useFin();
  const run=async(save=false)=>{
    const operation=beginFinOperation('query','calculating','Calculating from explicit inputs and authorized evidence');
    setBusy(true);setError('');
    try {
      let response;
      if(active==='portfolio'){
        const pairs=weights.split(',').map(x=>x.trim().split(':'));
        if(pairs.some(([s,w])=>!s||w===undefined||w.trim()===''||!Number.isFinite(Number(w))))throw new Error('Enter explicit symbol:percentage holdings, for example SUZLON:50,TATAPOWER:50. Include CASH explicitly if held.');
        if(new Set(pairs.map(([s])=>s.trim().toUpperCase())).size!==pairs.length)throw new Error('Each holding must appear once.');
        const holdings=Object.fromEntries(pairs.map(([s,w])=>[s.trim().toUpperCase(),Number(w)]));
        response=await runPortfolioRisk({preferences:{symbols:Object.keys(holdings).filter(s=>s!=='CASH'),history_source:'auto',lookback_years:5},assumptions:{weights:holdings,annual_risk_free_rate_pct:riskFree===''?null:Number(riskFree)},scope_mode:scopeMode,save_to_history:save});
      } else {
        const selected=docIds.length?docIds:(view==='compare'?comparisonDocumentIds:selectedDocumentId?[selectedDocumentId]:[]);
        if(!selected.length)throw new Error('Select at least one authorized report.');
        response=await runStatementAnalysis({document_ids:selected,scope_mode:scopeMode,selected_document_id:selectedDocumentId||null,save_to_history:save,question});
      }
      setResults(old=>({...old,[active]:response}));onResult?.(response);
      finishFinOperation('query',operation,{mood:'neutral',label:response.available?'Calculation ready':'Review missing evidence',caption:response.financial_report.conclusion});
      if(response.conversation_id)onSaved(response.conversation_id);
    }catch(e){setError(e.message||'Calculation unavailable. Review the inputs and retry.');finishFinOperation('query',operation,{mood:'error',label:'Calculation unavailable',caption:'Review the displayed inputs or source restriction and retry.'});}
    finally{setBusy(false);}
  };
  return <section hidden={!visible} className="financial-analytics model-card" aria-label="Shared financial calculations">
    <details key={view}><summary>{view==='portfolio'?'Portfolio historical risk':'Financial statement analysis and earnings quality'}</summary>
      {view==='research'&&<label>Calculation<select value={mode} onChange={e=>{setMode(e.target.value);setError('')}}><option value="statements">Statements &amp; earnings quality</option><option value="portfolio">Historical portfolio risk</option></select></label>}
      {active==='portfolio'&&<><p>Explicit long-only holdings must total 100%. Five-year adjusted weekly histories are aligned in one currency; missing weeks are excluded. Constant weights imply weekly rebalancing and cash earns zero.</p><label>Holdings (symbol:percentage)<input aria-label="Portfolio holdings" placeholder="SUZLON:50,TATAPOWER:50" value={weights} onChange={e=>setWeights(e.target.value)}/></label><label>Annual effective risk-free rate (%) — optional<input aria-label="Portfolio risk-free rate" type="number" step="any" value={riskFree} onChange={e=>setRiskFree(e.target.value)}/></label>{scopeMode!=='AUTO'&&<p role="status">The current report scope excludes public price histories. <button onClick={onSmartContext}>Use Smart Context</button> to run this public calculation.</p>}</>}
      {active==='statements'&&<><p>Calculations retain company, source, period, scope, currency, scale and definitions. Missing inputs remain unavailable. No report content is sent to public search.</p><div className="analytics-documents">{documents.map(d=><label key={d.document_id}><input type="checkbox" checked={docIds.includes(d.document_id)} onChange={()=>setDocIds(ids=>ids.includes(d.document_id)?ids.filter(x=>x!==d.document_id):[...ids,d.document_id])}/>{d.company_name||d.filename}</label>)}</div><small>{view==='compare'?'Without additional selections, the two compared reports are used.':'Without additional selections, the currently selected report is used.'}</small></>}
      <div className="analytics-actions"><button disabled={busy||(active==='portfolio'&&scopeMode!=='AUTO')} onClick={()=>run(false)}>{busy?'Calculating from validated inputs…':'Calculate'}</button><button disabled={busy||(active==='portfolio'&&scopeMode!=='AUTO')} onClick={()=>run(true)}>Calculate &amp; save in history</button></div>
      {active==='statements'&&<label>Focus question (optional)<input aria-label="Statement analysis question" placeholder="Compare profitability and operating cash generation" value={question} onChange={e=>setQuestion(e.target.value)}/></label>}
      {error&&<p role="alert">{error}</p>}
      {visible&&results[active]&&<FinancialResearchReport report={results[active].financial_report} externalSource={publicSourceUrl} onSource={onSource}/>}
    </details>
  </section>;
}
