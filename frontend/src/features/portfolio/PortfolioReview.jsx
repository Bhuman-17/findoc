import { useCallback, useEffect, useRef, useState } from 'react';
import { Cell, Pie, PieChart, ResponsiveContainer, Tooltip } from 'recharts';
import { FileSpreadsheet, MessageSquarePlus, ShieldAlert, ShieldCheck, Upload } from 'lucide-react';
import { getPortfolioReview, listPortfolios, loadSamplePortfolios, uploadPortfolio } from '../../services/api';
import { COLORS, allocationSlices, checkLabel, kpis, policyName } from './portfolioReview.mjs';

const tip = { background: 'var(--a-panel, #0F192B)', color: 'var(--a-text, #E6ECF4)', border: '1px solid var(--a-line-2, #2A3A55)', borderRadius: 10, fontSize: 12 };

/** Upload holdings or pick a sample portfolio; FinDoc checks it against the seven policies (deterministic rules). */
export default function PortfolioReview({ onAsk }) {
  const [portfolios, setPortfolios] = useState([]);
  const [selected, setSelected] = useState('');
  const [review, setReview] = useState(null);
  const [busy, setBusy] = useState('');
  const [error, setError] = useState('');
  const [notes, setNotes] = useState([]);
  const [risk, setRisk] = useState('Medium');
  const [dragging, setDragging] = useState(false);
  const fileInput = useRef(null);

  const open = useCallback(async id => {
    if (!id) { setReview(null); return; }
    setBusy('review'); setError('');
    try { setReview(await getPortfolioReview(id)); } catch (e) { setError(e.message); } finally { setBusy(''); }
  }, []);

  const refresh = useCallback(async (pick) => {
    try {
      const { portfolios: rows } = await listPortfolios();
      setPortfolios(rows);
      const id = pick ?? (rows[0]?.portfolio_id ?? '');
      setSelected(String(id)); if (id !== '') open(id);
    } catch (e) { setError(e.message); }
  }, [open]);

  useEffect(() => { refresh(); }, [refresh]);

  const samples = async () => {
    setBusy('samples'); setError('');
    try { const { portfolios: rows } = await loadSamplePortfolios(); setPortfolios(rows); if (rows[0]) { setSelected(String(rows[0].portfolio_id)); open(rows[0].portfolio_id); } }
    catch (e) { setError(e.message); } finally { setBusy(''); }
  };

  const upload = async file => {
    if (!file) return;
    setBusy('upload'); setError(''); setNotes([]);
    try {
      const name = file.name.replace(/\.[^.]+$/, '').replace(/[_-]+/g, ' ').trim() || 'My portfolio';
      const result = await uploadPortfolio(file, name, risk);
      setNotes(result.notes || []); setReview(result);
      await refresh(result.portfolio.portfolio_id);
    } catch (e) { setError(e.message); } finally { setBusy(''); if (fileInput.current) fileInput.current.value = ''; }
  };

  const slices = allocationSlices(review);
  const name = review?.portfolio?.name;
  return <section className="portfolio-review" aria-label="Portfolio review">
    <header className="pr-header">
      <div>
        <h2>Portfolio review</h2>
        <p>Upload your holdings or pick a sample portfolio. FinDoc checks them against the seven investment policies.</p>
      </div>
      <div className="pr-pickers">
      <label className="pr-risk">Your risk level
        <select value={risk} onChange={e => setRisk(e.target.value)}><option>Low</option><option>Medium</option><option>High</option></select>
      </label>
      {portfolios.length > 0 && <label className="pr-select">Portfolio
        <select value={selected} onChange={e => { setSelected(e.target.value); open(e.target.value); }}>
          {portfolios.map(p => <option key={p.portfolio_id} value={p.portfolio_id}>{p.name}{p.manager ? ` · ${p.manager}` : ''}{p.uploaded ? '' : ' (sample)'}</option>)}
        </select>
      </label>}
      </div>
    </header>

    <div className={`pr-drop${dragging ? ' is-dragging' : ''}`}
      onDragOver={e => { e.preventDefault(); setDragging(true); }} onDragLeave={() => setDragging(false)}
      onDrop={e => { e.preventDefault(); setDragging(false); upload(e.dataTransfer.files?.[0]); }}>
      <Upload size={26} aria-hidden="true"/>
      <div className="pr-drop-copy">
        <strong>{busy === 'upload' ? 'Reading your holdings…' : 'Drop your holdings file here'}</strong>
        <span>Excel or CSV with columns like Asset, Sector, Allocation % or Market value. It stays private to you.</span>
      </div>
      <input ref={fileInput} type="file" accept=".csv,.xlsx,.xlsm,.txt" hidden onChange={e => upload(e.target.files?.[0])}/>
      <button type="button" disabled={!!busy} onClick={() => fileInput.current?.click()}><FileSpreadsheet size={16}/> Choose file</button>
      {portfolios.every(p => p.uploaded) && <button type="button" className="pr-secondary" disabled={!!busy} onClick={samples}>{busy === 'samples' ? 'Loading…' : 'Load sample portfolios'}</button>}
    </div>
    {error && <p className="pr-error" role="alert">{error}</p>}
    {notes.map(n => <p key={n} className="pr-note">{n}</p>)}

    {!review && !busy && <div className="pr-empty">Choose a portfolio above, upload a file, or load the four sample portfolios to see a review.</div>}
    {busy === 'review' && <div className="pr-empty" role="status">Checking the portfolio against the policies…</div>}

    {review && busy !== 'review' && <>
      <div className="pr-kpis">{kpis(review).map(k => <div key={k.label} className={`pr-kpi${k.tone ? ` ${k.tone}` : ''}`}><span>{k.label}</span><strong>{k.value}</strong><small>{k.note}</small></div>)}</div>

      <div className="pr-grid">
        <section className="pr-card">
          <h3>Allocation in the data</h3>
          <div className="pr-donut">
            <ResponsiveContainer width={170} height={170}>
              <PieChart><Pie data={slices} dataKey="value" nameKey="name" innerRadius={52} outerRadius={78} paddingAngle={1} stroke="none">
                {slices.map((s, i) => <Cell key={s.name} fill={s.missing ? 'var(--a-missing, #1a2842)' : COLORS[i % COLORS.length]}/>)}
              </Pie><Tooltip contentStyle={tip} formatter={v => `${v}%`}/></PieChart>
            </ResponsiveContainer>
            <ul>{slices.map((s, i) => <li key={s.name} className={s.missing ? 'missing' : ''}><i style={{ background: s.missing ? 'var(--a-missing, #1a2842)' : COLORS[i % COLORS.length] }}/>{s.name}<b>{s.value}%</b></li>)}</ul>
          </div>
          {review.sectors?.length > 0 && <p className="pr-small">Largest sector: {review.sectors[0].name} at {review.sectors[0].pct.toFixed(1)}%.</p>}
        </section>

        <section className="pr-card pr-wide">
          <h3>Policy check</h3>
          <div className="pr-table-scroll"><table>
            <thead><tr><th>Holding</th><th>Weight</th><th>Limit</th><th>Result</th><th>Policy</th></tr></thead>
            <tbody>
              {review.checks.map(c => <tr key={c.asset}><td>{c.asset}</td><td>{c.allocation_pct}%</td><td>{c.issuer_limit_pct}%</td>
                <td><span className={`pr-pill ${c.issuer_limit_breached ? 'warn' : 'ok'}`}>{checkLabel(c)}</span></td><td>{policyName(c.policy_id, c.source_page)}</td></tr>)}
              {review.risk.map(r => <tr key={`${r.asset}-${r.risk_type}`}><td>{r.asset} · {r.risk_type || 'risk'} score</td><td>{r.risk_score} / 100</td><td>Tier {r.tier}</td>
                <td><span className={`pr-pill ${r.mandatory_escalation || r.human_review_required ? 'warn' : 'ok'}`}>{r.mandatory_escalation ? 'Must escalate' : r.human_review_required ? 'Needs review' : 'Within limits'}</span></td><td>{policyName(r.policy_id, r.source_pages || [])}</td></tr>)}
            </tbody>
          </table></div>
        </section>
      </div>

      <section className="pr-card">
        <h3>What the review team found</h3>
        <div className="pr-findings">
          <div><span>Portfolio &amp; allocation</span><p>{review.findings.portfolio_allocation}</p></div>
          <div><span>Risk &amp; stress</span><p>{review.findings.risk_stress}</p></div>
          <div><span>Compliance &amp; policy</span><p>{review.findings.compliance_policy}</p></div>
        </div>
        {review.gaps.length > 0 && <ul className="pr-gaps">{review.gaps.map(g => <li key={g}>{g}</li>)}</ul>}
        <div className="pr-actions">
          <span className={`pr-verdict ${review.needs_human_review ? 'warn' : 'ok'}`}>{review.needs_human_review ? <ShieldAlert size={15}/> : <ShieldCheck size={15}/>}{review.needs_human_review ? 'A person must review this before any change' : 'No rule needs escalation on the listed data'}</span>
          {onAsk && <button type="button" onClick={() => onAsk(`Evaluate the ${name} against the investment policies`)}><MessageSquarePlus size={16}/> Ask FinDoc about this portfolio</button>}
        </div>
      </section>
      <p className="pr-small">Advisory research from deterministic policy rules ({review.rule_version}); never an approval. Sample portfolios are synthetic course data.</p>
    </>}
  </section>;
}
