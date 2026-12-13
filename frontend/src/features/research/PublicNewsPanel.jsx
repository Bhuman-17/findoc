import {useState} from 'react';
import {getPublicFinancialResearch} from '../../services/api';
import FinancialResearchReport,{publicSourceUrl} from '../investment/FinancialResearchReport';
import './PublicSkillPanel.css';

const topics=['Global financial markets','Indian financial markets','US financial markets','Global economy','Banking industry','Energy industry','Technology industry','Healthcare industry','Motilal Oswal','Jio IPO'];

/** One mounted, session-shared result. The server owns query and source policy. */
export default function PublicNewsPanel({visible,scopeMode,onAsk}){
  const [topic,setTopic]=useState(topics[0]);
  const [provider,setProvider]=useState('auto');
  const [result,setResult]=useState(null);
  const [busy,setBusy]=useState(false);
  const [error,setError]=useState('');
  const excluded=scopeMode!=='AUTO';
  async function search(){
    setBusy(true);setError('');setResult(null);
    try{setResult({topic,...await getPublicFinancialResearch(`${topic} news`,scopeMode,provider)});}
    catch(e){setError(e.message||'Financial news is unavailable.');}
    finally{setBusy(false);}
  }
  return <section hidden={!visible} className="research-list-card public-skill-panel" aria-label="Shared financial news">
    <details><summary>Financial and market news</summary>
      <p>Explore global markets, the economy and industries using original publisher pages. Dates and evidence gaps stay visible.</p>
      <div className="public-skill-actions"><label>News topic <select aria-label="Financial news topic" value={topic} disabled={busy} onChange={e=>setTopic(e.target.value)}>{topics.map(t=><option key={t}>{t}</option>)}</select></label>
        <label>Search provider <select aria-label="Financial research provider" value={provider} disabled={busy} onChange={e=>setProvider(e.target.value)}><option value="auto">Automatic fallback</option><option value="tavily">Tavily only</option><option value="exa">Exa only</option><option value="hybrid">Tavily + Exa</option></select></label>
        <button disabled={excluded||busy} onClick={search}>{busy?'Checking publishers…':'Find financial news'}</button>
        <button disabled={excluded||busy} onClick={()=>onAsk(`${result?.topic||topic} news`)}>Discuss with Fin</button>
      </div>
      {excluded&&<p role="status">Choose Smart Context for public news. Your report source restriction is retained.</p>}
      {busy&&<p role="status">Searching public sources and checking original pages…</p>}
      {error&&<p role="alert">{error}</p>}
      {result&&!excluded&&visible&&<><p><strong>{result.topic}</strong> · Shared session result · {result.web_search?.provider}{result.web_search?.cache_hit?' · Cached':''}</p><FinancialResearchReport report={result.financial_report} externalSource={publicSourceUrl} onSource={()=>{}}/></>}
      <small>Provider quotas and publisher access apply. News is separate from audited accounts and does not start an Investment Board evaluation.</small>
    </details>
  </section>;
}
