import { ShieldCheck } from 'lucide-react';
import './PolicySummaryCard.css';

// Policy documents show their rules, not Revenue / Net income tiles (P1.2). Each rule is quoted from the
// policy page and carries a page chip that opens the PDF at that page.
export default function PolicySummaryCard({ dashboard, title, onOpenPage }) {
  const groups = dashboard?.policy_summary || [];
  return (
    <section className="policy-summary" aria-label="Policy summary">
      <header className="policy-summary-head">
        <span className="policy-summary-icon"><ShieldCheck size={20}/></span>
        <div>
          <span className="policy-summary-kicker">POLICY SUMMARY</span>
          <strong>{title || dashboard?.filename || dashboard?.company}</strong>
          <small>{dashboard?.pages ? `${dashboard.pages} pages` : ''}{dashboard?.passages ? ` · ${dashboard.passages} passages` : ''}</small>
        </div>
      </header>
      {groups.length === 0
        ? <p className="policy-summary-empty">No numbered rules were found on these pages. Ask a question about this policy to search its full text.</p>
        : <div className="policy-summary-grid">
            {groups.map(g => (
              <div className="policy-group" key={g.key}>
                <h3>{g.label}</h3>
                <ul>
                  {g.items.map((item, i) => (
                    <li key={i}>
                      <span>{item.text}</span>
                      {item.page != null && (
                        <button type="button" className="page-chip" title={`Open page ${item.page}`}
                                onClick={() => onOpenPage?.(item.page)}>p.{item.page}</button>
                      )}
                    </li>
                  ))}
                </ul>
              </div>
            ))}
          </div>}
      {dashboard?.note && <p className="policy-summary-note">{dashboard.note}</p>}
    </section>
  );
}
