// v1 Investment Board question box (V1Board): one question plus Attach documents / Paste PDF link / Use web research /
// Use my portfolio, then "Ask the Board". The question is read by the same intent step chat uses (/api/board/intent),
// so amounts, years, risk and company names come from the user's own words; nothing is guessed here.
import { useEffect, useRef, useState } from 'react';
import { Plus } from 'lucide-react';
import { classifyBoardIntent, getPageHistoryItem, listPageHistory } from '../../services/api';
import { rebalanceText } from '../pages/pageData.mjs';

export default function BoardQuestion({ board, documents = [], scopeMode, selectedDocumentId, conversationId, onConversation, onPasteLink, seed }) {
  const [text, setText] = useState('');
  const [attached, setAttached] = useState([]);
  const [picker, setPicker] = useState('');            // '', 'docs' or 'portfolio'
  const [web, setWeb] = useState(true);
  const [portfolios, setPortfolios] = useState(null);
  const [portfolio, setPortfolio] = useState(null);     // { name, text }
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState('');
  const [options, setOptions] = useState(false);
  const box = useRef(null);
  const active = ['queued', 'running', 'correcting'].includes(board.run?.status);

  useEffect(() => { if (seed?.text != null) { setText(seed.text); if (seed.attach) setAttached(seed.attach.slice(0, 5)); box.current?.focus(); } }, [seed]);
  useEffect(() => {
    if (picker !== 'portfolio' || portfolios) return;
    listPageHistory('portfolio').then(d => setPortfolios(d.portfolios || [])).catch(() => setPortfolios([]));
  }, [picker, portfolios]);

  const usePortfolio = async pf => {
    setPicker('');
    try {
      const item = await getPageHistoryItem(pf.last_id);
      const req = item?.result?.sections?.board_request;
      if (!req) { setNote(`"${pf.name}" has no saved holdings to send. Re-check it on Portfolio check-up first.`); return; }
      setPortfolio({ name: pf.name, text: rebalanceText({ risk: req.risk, total: req.total_inr || 0, holdings: req.holdings || [], extra: 0 }) });
    } catch (e) { setNote(e.message); }
  };

  const ask = async e => {
    e?.preventDefault();
    const question = [text.trim(), portfolio?.text].filter(Boolean).join(' ');
    if (question.length < 8 || busy || active) return;
    setBusy(true); setNote(''); board.setError('');
    const docs = attached.length ? attached : (scopeMode === 'CURRENT' && selectedDocumentId ? [selectedDocumentId] : []);
    try {
      const intent = await classifyBoardIntent({ query: question, document_ids: docs, scope_mode: docs.length ? 'CURRENT' : 'AUTO',
        selected_document_id: docs[0] || null });
      if (intent.clarification) { setNote(intent.clarification); return; }
      if (!intent.investment) { setNote(intent.response_message || 'Ask an investment question, for example an amount, a period and the companies or funds you are considering.'); return; }
      const prefs = intent.market_preferences ? { ...intent.market_preferences, web_research: web } : null;
      const result = await board.start({
        objective: question, valuation_scenario: null, parent_run_id: null, source_mode: intent.source_mode || 'reports',
        market_preferences: intent.source_mode === 'indian_market' ? prefs : null,
        document_ids: intent.source_mode === 'reports' ? (intent.document_ids?.length ? intent.document_ids : docs) : (intent.document_ids || []),
        scope_mode: docs.length ? 'CURRENT' : (scopeMode || 'AUTO'), selected_document_id: docs[0] || null, conversation_id: conversationId || null,
        horizon: intent.horizon || 'long-term', risk_preference: intent.risk_preference || 'balanced', holdings: intent.holdings || [],
        allow_market: intent.source_mode === 'reports' ? (web || Boolean(intent.allow_market)) : false, market_query: intent.market_query || '',
        qa_scenario: 'none', qa_reasoning_fixture: false });
      if (result?.run_id) onConversation?.(result.request?.conversation_id);
    } catch (err) {
      board.setError(typeof err.message === 'string' ? err.message : 'Could not start the Board.');
    } finally { setBusy(false); }
  };

  const docName = d => d.display_name || d.company_name || d.filename;
  // Mobile v3.1 (phones): the attach / portfolio / web-research tools sit behind one "Options" link.
  const optionsSummary = [attached.length ? `${attached.length} document${attached.length > 1 ? 's' : ''}` : '', portfolio ? 'uses your portfolio' : '', web ? 'web research on' : 'web research off'].filter(Boolean).join(' · ');
  return (
    <form className={`v1-card b2v1-question${options ? ' mv31-opts-open' : ''}`} onSubmit={ask} aria-label="Your question">
      <label className="v1-label" htmlFor="b2v1-q">Your question</label>
      <textarea id="b2v1-q" ref={box} rows={3} value={text} onChange={e => setText(e.target.value)} placeholder="I have ₹10 lakh for 5 years at medium risk. How should I invest it?"
        onKeyDown={e => { if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) ask(e); }}/>
      <div className="mv31-options"><button type="button" aria-expanded={options} onClick={() => setOptions(v => !v)}>Options</button><span>{optionsSummary}</span></div>
      <div className="v1-row b2v1-tools">
        <div className="b2v1-pop">
          <button type="button" className={`v1-chip ${attached.length ? 'on' : ''}`} aria-expanded={picker === 'docs'} onClick={() => setPicker(p => (p === 'docs' ? '' : 'docs'))}>
            <Plus size={13} aria-hidden="true"/>{attached.length ? `${attached.length} document${attached.length > 1 ? 's' : ''} attached` : 'Attach documents'}</button>
          {picker === 'docs' && <div className="b2v1-menu" role="group" aria-label="Attach documents">
            {documents.length ? documents.map(d => <label key={d.document_id} className="b2v1-opt">
              <input type="checkbox" checked={attached.includes(d.document_id)}
                onChange={e => setAttached(a => (e.target.checked ? [...a, d.document_id].slice(0, 5) : a.filter(x => x !== d.document_id)))}/>{docName(d)}</label>)
              : <p className="v1-note">No documents yet. Add one in My reports.</p>}
            <button type="button" className="v1-btn v1-btn-sm" onClick={() => setPicker('')}>Done</button>
          </div>}
        </div>
        {onPasteLink && <button type="button" className="v1-chip" onClick={onPasteLink}>Paste PDF link</button>}
        <button type="button" className="v1-chip" aria-pressed={web} onClick={() => setWeb(v => !v)}>Use web research</button>
        <div className="b2v1-pop">
          <button type="button" className={`v1-chip ${portfolio ? 'on' : ''}`} aria-expanded={picker === 'portfolio'}
            onClick={() => (portfolio ? setPortfolio(null) : setPicker(p => (p === 'portfolio' ? '' : 'portfolio')))}>
            {portfolio ? `Use my portfolio: ${portfolio.name} ✕` : 'Use my portfolio'}</button>
          {picker === 'portfolio' && <div className="b2v1-menu" role="group" aria-label="Saved portfolios">
            {portfolios == null ? <p className="v1-note">Loading…</p> : portfolios.length
              ? portfolios.map(pf => <button type="button" key={pf.name} className="b2v1-opt" onClick={() => usePortfolio(pf)}>{pf.name}
                  {pf.last_score != null && <span className="v1-muted"> · {Math.round(pf.last_score)}/100</span>}</button>)
              : <p className="v1-note">No saved portfolios yet. Save one on Portfolio check-up.</p>}
          </div>}
        </div>
        <button type="submit" className="v1-btn v1-primary b2v1-ask" disabled={busy || active || (text.trim().length + (portfolio ? 20 : 0)) < 8}>
          {busy ? 'Starting…' : active ? 'The Board is working…' : 'Ask the Board'}</button>
      </div>
      {note && <p className="v1-note" role="status">{note}</p>}
      <div className="mv31-how" aria-label="How it works"><p className="mv31-label">HOW IT WORKS</p>
        <ol>{[['Plan', 'Fin picks the specialists your question needs.'], ['Research', 'Up to 12 agents work in parallel.'], ['Check', 'A Critic verifies every number.']]
          .map(([t, d], i) => <li key={t}><span aria-hidden="true">{i + 1}</span><div><strong>{t}</strong><small>{d}</small></div></li>)}</ol></div>
    </form>
  );
}
