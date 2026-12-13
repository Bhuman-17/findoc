// B-22 (v1.1): "Ask about this" under a Compare or Portfolio result. Follow-ups keep this result as context (the server
// loads the user's own result by job/history id). Charts come only from the result's numbers, with Download PNG and,
// for comparisons of uploaded reports, Add to dashboard.
import { useState } from 'react';
import { MessageSquarePlus, Send } from 'lucide-react';
import { askAboutResult, pinChart } from '../../services/api';
import ChartAnswerCard from '../v1/ChartAnswerCard.jsx';
import { Card } from './PageParts';

export default function AskAboutThis({ jobId, historyId, examples = [], pinDocumentId = null, label = 'this result' }) {
  const [q, setQ] = useState('');
  const [thread, setThread] = useState([]);
  const [busy, setBusy] = useState(false);
  if (!jobId && !historyId) return null;
  const ask = async text => {
    const question = (text ?? q).trim();
    if (!question || busy) return;
    setBusy(true); setQ('');
    try {
      const res = await askAboutResult({ question, job_id: jobId || null, history_id: historyId || null,
        history: thread.slice(-4).map(t => ({ q: t.q, a: t.a })) });
      setThread(t => [...t, { q: question, a: res.answer, cards: res.cards || [], ok: res.ok !== false }]);
    } catch (e) {
      setThread(t => [...t, { q: question, a: e.message || 'Could not answer right now.', cards: [], ok: false }]);
    } finally { setBusy(false); }
  };
  return <Card title="Ask about this" meta={`follow-ups keep ${label} as context`}>
    {thread.map((t, i) => <div key={i} className="pg-ask-turn">
      <p className="pg-ask-q"><MessageSquarePlus size={14} aria-hidden="true"/> {t.q}</p>
      <p className={t.ok ? 'pg-ask-a' : 'pg-note'}>{t.a}</p>
      {t.cards.map((c, j) => <ChartAnswerCard key={j} card={c} onPin={pinDocumentId ? spec => pinChart(pinDocumentId, spec) : undefined}/>)}
    </div>)}
    <form className="pg-ask-form" onSubmit={e => { e.preventDefault(); ask(); }}>
      <input aria-label={`Ask about ${label}`} value={q} onChange={e => setQ(e.target.value)} disabled={busy}
        placeholder="Ask a follow-up, or ask for a chart" maxLength={600}/>
      <button type="submit" className="pg-btn" disabled={busy || !q.trim()}><Send size={14} aria-hidden="true"/> {busy ? 'Working…' : 'Ask'}</button>
    </form>
    {examples.length > 0 && thread.length === 0 && <div className="pg-chips" role="group" aria-label="Example follow-ups">
      {examples.map(x => <button key={x} type="button" className="pg-chip" disabled={busy} onClick={() => ask(x)}>{x}</button>)}</div>}
  </Card>;
}
