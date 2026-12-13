// Exact answer card (2.2): a ranking, top-N, total or growth calculated from table rows stored for the user's report.
// Shows the EXACT marker, the page chip, the rows and "Show how it was calculated" (plain-English steps + the safe query).
import { useState } from 'react';
import { PageChip } from './V1Parts.jsx';

const fmt = v => (v == null ? '—' : Number(v).toLocaleString('en-IN', { maximumFractionDigits: 2 }));
const pct = v => (v == null ? '' : `${v > 0 ? '+' : ''}${v.toFixed(1)}%`);

export default function ExactTableCard({ card }) {
  const [open, setOpen] = useState(false);
  const rows = Array.isArray(card?.rows) ? card.rows : [];
  if (!rows.length) return null;
  const growth = card.kind === 'growth';
  const unit = card.unit ? ` ${card.unit}` : '';
  return <div className="v1-card v1-exact" data-testid="exact-card">
    <div className="v1-exact-head">
      <span className="v1-exact-badge">{card.marker || 'EXACT · calculated from table rows'}</span>
      <PageChip page={card.page} table image={card.source === 'chart_image'}/>
    </div>
    <p className="v1-exact-headline">{card.headline}</p>
    <table className="v1-exact-table">
      <caption>{card.table_title}{card.column ? ` · ${card.column}` : ''}</caption>
      <thead><tr>
        {card.kind !== 'sum' && <th scope="col">#</th>}
        <th scope="col">Row</th>
        {growth && <th scope="col" className="num">Before</th>}
        <th scope="col" className="num">Value{unit}</th>
        <th scope="col" className="num">{growth ? 'Growth' : 'Share'}</th>
      </tr></thead>
      <tbody>{rows.map(r => <tr key={r.label}>
        {card.kind !== 'sum' && <td>{r.rank ?? ''}</td>}
        <td>{r.label}</td>
        {growth && <td className="num">{fmt(r.previous)}</td>}
        <td className="num">{fmt(r.value)}</td>
        <td className="num">{growth ? pct(r.growth) : r.share == null ? '' : `${r.share.toFixed(1)}%`}</td>
      </tr>)}</tbody>
    </table>
    <button type="button" className="v1-btn v1-btn-ghost" aria-expanded={open} onClick={() => setOpen(o => !o)}>
      {open ? 'Hide how it was calculated' : 'Show how it was calculated'}
    </button>
    {open && <div className="v1-exact-how">
      <ol>{(card.steps || []).map(s => <li key={s}>{s}</li>)}</ol>
      {card.query && <><p className="v1-exact-q">Safe, read-only query (only your own rows; row and time limits):</p><pre><code>{card.query}</code></pre></>}
    </div>}
  </div>;
}
