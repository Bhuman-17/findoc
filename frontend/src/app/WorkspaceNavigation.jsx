import { Bot, FolderOpen, GitCompareArrows, PieChart, TrendingUp, Workflow } from 'lucide-react';
import { NAV } from '../features/pages/pageData.mjs';

const ICONS = { assistant: Bot, markets: TrendingUp, board: Workflow, portfolio: PieChart, compare: GitCompareArrows, dashboard: FolderOpen };

/** Workspace navigation (MASTER RUN 2): Ask FinDoc, Markets today, Investment Board, Portfolio check-up,
 *  Compare companies, My reports. Report analysis panels now open per document inside My reports. */
export default function WorkspaceNavigation({ view, onChange, vertical = false }) {
  return <nav className={vertical ? 'side-nav' : 'view-switch'} aria-label="Workspace view">
    {NAV.map(([key, label]) => { const Icon = ICONS[key]; return <button key={key} className={view === key ? 'active' : ''}
      aria-current={view === key ? 'page' : undefined} onClick={() => onChange(key)}><Icon size={vertical ? 17 : 15} aria-hidden="true"/>{' '}{label}</button>; })}
  </nav>;
}
