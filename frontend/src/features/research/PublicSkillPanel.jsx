import {useState} from 'react';
import {getPublicFinancialResearch} from '../../services/api';
import FinancialResearchReport, {publicSourceUrl} from '../investment/FinancialResearchReport';
import './PublicSkillPanel.css';

const companies = ['Suzlon Energy', 'Tata Power', 'Tata Steel', 'TCS', 'Reliance Industries'];

/** One mounted panel across workspaces; no duplicate calculator or private-data search. */
export default function PublicSkillPanel({scopeMode, onAsk, visible}) {
  const [company, setCompany] = useState(companies[0]);
  const [capability, setCapability] = useState('weekly technical indicators');
  const [result, setResult] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const excluded = scopeMode === 'CURRENT';
  const run = async () => {
    setBusy(true); setError(''); setResult(null);
    try { setResult(await getPublicFinancialResearch(`Analyze ${capability} for ${company}`, scopeMode)); }
    catch (err) { setError(err.message || 'Public history is unavailable.'); }
    finally { setBusy(false); }
  };
  return <section hidden={!visible} className="research-list-card public-skill-panel" aria-label="Shared public weekly analysis">
    <details><summary>Shared public weekly analysis</summary>
      <p>Weekly technical indicators and historical tail risk use the same governed calculations as Investment Board. Public adjusted history is separate from your selected financial report.</p>
      <div className="public-skill-actions"><label>Public company <select aria-label="Weekly analysis company" value={company} disabled={busy} onChange={e=>setCompany(e.target.value)}>{companies.map(name=><option key={name}>{name}</option>)}</select></label>
      <label>Analysis <select aria-label="Public analysis capability" value={capability} disabled={busy} onChange={e=>setCapability(e.target.value)}><option value="weekly technical indicators">Weekly technical indicators</option><option value="historical tail risk">Historical tail risk (VaR / expected shortfall)</option></select></label>
      <button disabled={busy || excluded} onClick={run}>{busy ? 'Retrieving verified history…' : 'Run analysis'}</button>
      <button disabled={busy || excluded} onClick={()=>onAsk(`Analyze ${capability} for ${company}`)}>Discuss with Fin</button></div>
      {excluded && <p role="status">Selected Only excludes public market history. Choose Smart Context to run this analysis.</p>}
      {error && <p role="alert">{error}</p>}
      {result && visible && !excluded && <FinancialResearchReport report={result.financial_report} externalSource={publicSourceUrl} onSource={()=>{}}/>}
      <small>Results stay available across workspaces in this session. Chat analyses use existing conversation persistence.</small>
    </details>
  </section>;
}
