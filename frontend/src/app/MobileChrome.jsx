// Mobile v2 (v1.3): phone/tablet chrome only. Everything here is hidden at >= 1024 px (mobile-v2.css), so the desktop
// layout is unchanged. Nothing is removed on phones: the bottom tab bar + More page reach every page and every action
// that the desktop sidebar, account menu and top bar offer, with the same role checks.
import { useEffect, useState } from 'react';
import {
  Activity, ArrowLeft, ChevronLeft, ChevronRight, ClipboardCheck, Clock3, Cpu, FileDown, FileText, FolderOpen, GitCompareArrows, LayoutGrid,
  LogOut, Menu, MessageSquare, Mic, Monitor, Moon, Network, PanelRight, PieChart, Plus, RefreshCw, Sparkles, Sun, TrendingUp, Upload, Users, X,
} from 'lucide-react';
import { BrandMark, Wordmark } from './BrandMark';

export const MOBILE_TITLES = {
  assistant: 'Ask FinDoc', markets: 'Markets today', board: 'Investment Board', portfolio: 'Portfolio check-up',
  compare: 'Compare companies', dashboard: 'My reports', admin: 'Admin console', research: 'Report analysis', more: 'More',
};
const TABS = [['assistant', 'Ask', MessageSquare], ['markets', 'Markets', TrendingUp], ['board', 'Board', Users],
  ['portfolio', 'Portfolio', PieChart], ['more', 'More', LayoutGrid]];
// Pages reached from More on phones; their header shows a back arrow to More.
const SUB_PAGES = { compare: 'more', dashboard: 'more', admin: 'more', research: 'dashboard' };
export const openHistorySheet = source => window.dispatchEvent(new CustomEvent('findoc:history', { detail: { source } }));

// Mobile v3 (<= 768 px): header = logo + page title + at most one icon + avatar. Tablets 769-1023 px keep the v2
// header (menu + all icons). The icons that leave the v3 header live in the composer's + menu (Ask) or on More.
export function MobileHeader({ view, onBack, onMenu, actions, title, onTitleBack, avatar, onAvatar }) {
  const back = SUB_PAGES[view];
  return <header className={`mv2-header${onTitleBack ? ' mv3-in-chat' : ''}`}>
    {back
      ? <button type="button" className="mv2-icon-btn mv2-back" aria-label={`Back to ${MOBILE_TITLES[back]}`} onClick={() => onBack(back)}><ArrowLeft size={22} aria-hidden="true"/></button>
      : <button type="button" className="mv2-icon-btn mv2-menu-btn" aria-label="Open navigation" onClick={onMenu}><Menu size={22} aria-hidden="true"/></button>}
    {onTitleBack && <button type="button" className="mv2-icon-btn mv3-chat-back" aria-label="Back to Ask home" onClick={onTitleBack}><ChevronLeft size={24} aria-hidden="true"/></button>}
    <div className="mv2-brand">
      <BrandMark size={28}/>
      {view === 'assistant' ? <span className="mv2-wordmark"><Wordmark/></span> : <h1 className="mv2-title">{MOBILE_TITLES[view] || 'FinDoc'}</h1>}
      <span className="mv3-title" aria-hidden="true">{title || MOBILE_TITLES[view] || 'FinDoc'}</span>
    </div>
    <div className="mv2-header-actions">{actions}</div>
    {avatar && <button type="button" className="mv3-avatar-btn" aria-label="Account and settings" onClick={onAvatar}><span aria-hidden="true">{avatar}</span></button>}
  </header>;
}

// One icon per page in the v3 header (mv3-primary); the others stay for the tablet header.
const PRIMARY = { assistant: 'history', board: 'history', portfolio: 'history', compare: 'history', markets: 'quick', dashboard: 'upload' };
// v3.1: at most two ghost icons; the second one on Ask is New chat.
const SECONDARY = { assistant: 'new' };
export function HeaderActions({ view, conversationId, hasAnswers, evidenceOpen, onNewChat, onEvidence, onDownload, onUpload, onQuickAsk }) {
  const history = { assistant: 'ask', board: 'board', portfolio: 'portfolio', compare: 'compare' }[view];
  const primary = k => (PRIMARY[view] === k ? ' mv3-primary' : SECONDARY[view] === k ? ' mv3-primary mv31-second' : '');
  return <>
    {history && <button type="button" className={`mv2-icon-btn mv2-history-btn${primary('history')}`} aria-label={view === 'board' ? 'Past runs' : 'History'}
      onClick={() => openHistorySheet(history)}><Clock3 size={21} aria-hidden="true"/></button>}
    {view === 'assistant' && hasAnswers && <button type="button" className={`mv2-icon-btn mv2-evidence-btn ${evidenceOpen ? 'active' : ''}`}
      aria-label="Evidence" aria-expanded={evidenceOpen} onClick={onEvidence}><PanelRight size={21} aria-hidden="true"/><span className="sr-only">Evidence</span></button>}
    {view === 'assistant' && conversationId && <button type="button" className="mv2-icon-btn" aria-label="Download this analysis as a PDF" onClick={onDownload}><FileDown size={21} aria-hidden="true"/></button>}
    {view === 'assistant' && <button type="button" className={`mv2-icon-btn${primary('new')}`} aria-label="New chat" onClick={onNewChat}><Plus size={22} aria-hidden="true"/></button>}
    {view === 'dashboard' && <button type="button" className={`mv2-pill-btn${primary('upload')}`} aria-label="Upload a report" onClick={onUpload}><Plus size={16} aria-hidden="true"/><span className="mv3-pill-text"> Upload</span></button>}
    {/* Phones: the floating Fin dock is hidden, so its quick "Ask about this page" drawer opens from here (and from More). */}
    {view !== 'assistant' && view !== 'more' && <button type="button" className={`mv2-icon-btn mv2-quick-ask${primary('quick')}`} aria-label="Ask FinDoc about this page" onClick={onQuickAsk}><Sparkles size={21} aria-hidden="true"/></button>}
  </>;
}

/** Bottom sheet for phones (scope picker, + menu, memory). Rendered only while open, so desktop never sees it. */
export function MobileSheet({ title, onClose, children, labelledBy = 'mv3-sheet-title' }) {
  useEffect(() => {
    const onKey = e => { if (e.key === 'Escape') onClose(); };
    document.addEventListener('keydown', onKey);
    return () => document.removeEventListener('keydown', onKey);
  }, [onClose]);
  return <div className="mv3-sheet-backdrop" onMouseDown={onClose}>
    <section className="mv3-sheet" role="dialog" aria-modal="true" aria-labelledby={labelledBy} onMouseDown={e => e.stopPropagation()}>
      <div className="mv3-sheet-head"><h2 id={labelledBy}>{title}</h2>
        <button type="button" className="mv2-icon-btn" aria-label="Close" onClick={onClose}><X size={20} aria-hidden="true"/></button></div>
      <div className="mv3-sheet-body">{children}</div>
    </section>
  </div>;
}

const HOME_ICONS = { 'Live market': TrendingUp, Markets: TrendingUp, News: TrendingUp, Calculator: Sparkles, 'Your portfolio': PieChart, Documents: FileText };
/** Ask home on phones (design v3.1 Main.dc.html): greeting, three starter rows, recent chats (real data). */
export function AskHome({ greeting, name, starters, last, recent = [], onAsk, onContinue }) {
  const chats = recent.length ? recent : (last ? [last] : []);
  return <section className="mv3-home" aria-label="Ask FinDoc home">
    <h2 className="mv3-ask-title"><span className="mv31-hello">{greeting}{name ? `, ${name}` : ''}.</span> <span className="mv31-ask">What should we look into?</span></h2>
    <div className="mv31-starters">{starters.slice(0, 3).map(([kind, , q]) => {
      const Icon = HOME_ICONS[kind] || Sparkles;
      return <button type="button" key={q} className="mv31-row" onClick={() => onAsk(q)}>
        <span className="mv31-ico"><Icon size={18} aria-hidden="true"/></span><span className="mv31-text">{q}</span><ChevronRight size={18} aria-hidden="true"/></button>;
    })}</div>
    {chats.length > 0 && <><p className="mv31-label">RECENT</p>
      <div className="mv31-recent">{chats.slice(0, 3).map(c => <button type="button" key={c.id} className="mv31-row mv31-chat" onClick={() => onContinue(c.id)}>
        <span className="mv31-text"><strong>{c.title}</strong>{c.when && <small>{c.when}</small>}</span><ChevronRight size={18} aria-hidden="true"/></button>)}</div></>}
  </section>;
}

/** Composer on phones (v3.1): one pill = + menu (attach, documents scope, PDF, memory, voice) | input | send. */
export function ComposerTools({ scopeLabel, onMenu }) {
  return <div className="mv3-composer-tools">
    <button type="button" className="mv3-plus" aria-label={`More: attach a report, documents (${scopeLabel}), download, memory, voice`} onClick={onMenu}><Plus size={22} aria-hidden="true"/></button>
  </div>;
}

export function MobileTabBar({ view, onChange }) {
  const current = SUB_PAGES[view] || view === 'more' ? 'more' : view;
  return <nav className="mv2-tabbar" aria-label="Main">
    {TABS.map(([key, label, Icon]) => <button type="button" key={key} className={current === key ? 'active' : ''}
      aria-current={current === key ? 'page' : undefined} onClick={() => onChange(key)}><Icon size={22} aria-hidden="true"/><span>{label}</span></button>)}
  </nav>;
}

function Row({ icon: Icon, label, hint, onClick, danger }) {
  return <button type="button" className={`mv2-row ${danger ? 'danger' : ''}`} onClick={onClick}>
    <Icon size={20} aria-hidden="true"/><span className="mv2-row-label">{label}</span>{hint != null && <span className="mv2-row-hint">{hint}</span>}
    {!danger && <ChevronRight size={18} aria-hidden="true" className="mv2-row-chev"/>}
  </button>;
}

// More (design More.dc.html): profile, then grouped lists. Every destination and action from v2 stays.
export function MobileMore({ profileEmail, initial, role, roleNote, isLocal, isAdmin, isReviewer, documentsCount, openReviews, themePreference,
  tokenUsage, onNavigate, onReviews, onEvaluation, onTheme, onAddDocument, onRefresh, onSignOut, onQuickAsk }) {
  const ThemeIcon = themePreference === 'dark' ? Moon : themePreference === 'light' ? Sun : Monitor;
  return <section className="mv2-more" aria-label="More">
    <div className="mv2-profile">
      <div className="mv2-avatar" aria-hidden="true">{initial}</div>
      <div className="mv2-profile-copy"><strong title={profileEmail}>{profileEmail}</strong><span>{isLocal ? 'Local session' : 'Signed in with Auth0'}</span></div>
      <b className="mv2-role" title={roleNote}>{role}</b>
    </div>
    <span className="mv2-section-label mv3-group-label">TOOLS</span>
    <nav className="mv2-group" aria-label="Tools">
      <Row icon={GitCompareArrows} label="Compare companies" onClick={() => onNavigate('compare')}/>
      <Row icon={FolderOpen} label="My reports" hint={documentsCount || null} onClick={() => onNavigate('dashboard')}/>
      {onQuickAsk && <Row icon={Sparkles} label="Ask Fin about a page" onClick={onQuickAsk}/>}
    </nav>
    {(isReviewer || isAdmin) && <span className="mv2-section-label mv3-group-label">TEAM</span>}
    {(isReviewer || isAdmin) && <nav className="mv2-group" aria-label="Review and administration">
      {isReviewer && <Row icon={ClipboardCheck} label="Review queue" hint={openReviews ? `${openReviews} open` : null} onClick={onReviews}/>}
      {isAdmin && <Row icon={Network} label="Admin console" hint="SLOs" onClick={() => onNavigate('admin')}/>}
      {isReviewer && <Row icon={Activity} label="Evaluation Lab" onClick={onEvaluation}/>}
    </nav>}
    <span className="mv2-section-label">SETTINGS</span>
    <nav className="mv2-group" aria-label="Settings">
      <Row icon={ThemeIcon} label="Theme" hint={themePreference === 'system' ? 'Match device' : themePreference === 'light' ? 'Light' : 'Dark'} onClick={onTheme}/>
      <div className="mv2-row static"><Mic size={20} aria-hidden="true"/><span className="mv2-row-label">Voice</span><span className="mv2-row-hint">English</span></div>
      <Row icon={Upload} label="Add a document" onClick={onAddDocument}/>
      <Row icon={RefreshCw} label="Refresh data" onClick={onRefresh}/>
      {isAdmin && tokenUsage && <div className="mv2-row static" title={tokenUsage.title}><Cpu size={20} aria-hidden="true"/><span className="mv2-row-label">Token usage · this analysis</span><span className="mv2-row-hint">{tokenUsage.total}</span></div>}
      {!isLocal && <Row icon={LogOut} label="Sign out" onClick={onSignOut} danger/>}
    </nav>
    <p className="mv2-disclaimer">AI-generated answers can make mistakes. Not investment advice.</p>
  </section>;
}

/** Phones: tap a chart to open it full screen; the close button (or Escape) returns. Nothing changes on desktop. */
export function useChartExpand() {
  const [open, setOpen] = useState(null);
  useEffect(() => {
    const phone = () => window.matchMedia?.('(max-width: 767px)').matches;
    const onClick = e => {
      if (!phone() || open) return;
      const chart = e.target.closest?.('.recharts-wrapper');
      if (!chart || e.target.closest('button, a, select, input')) return;
      // Prefer the whole card (title, legend, table) over the inner chart box.
      const card = ['.series-card', '.chart-card', '.v1-chart-card', '.answer-chart', '.fin-generated-chart', 'figure', 'section', 'article']
        .map(sel => chart.closest(sel)).find(Boolean) || chart.parentElement;
      card.classList.add('mv2-chart-full'); document.body.classList.add('mv2-chart-lock'); setOpen(card);
      window.dispatchEvent(new Event('resize'));
    };
    document.addEventListener('click', onClick);
    return () => document.removeEventListener('click', onClick);
  }, [open]);
  // Phones: long chart titles are cut to one line; a tap shows the whole title (and a second tap shortens it again).
  useEffect(() => {
    const onTitle = e => {
      if (!window.matchMedia?.('(max-width: 767px)').matches) return;
      const title = e.target.closest?.('.answer-chart-head figcaption, .chart-card .card-head strong');
      if (!title) return;
      title.classList.toggle('mv2-title-open');
      if (!title.title) title.title = title.textContent;
    };
    document.addEventListener('click', onTitle);
    return () => document.removeEventListener('click', onTitle);
  }, []);
  useEffect(() => {
    if (!open) return undefined;
    const onKey = e => { if (e.key === 'Escape') close(); };
    document.addEventListener('keydown', onKey);
    return () => document.removeEventListener('keydown', onKey);
  });
  const close = () => { open?.classList.remove('mv2-chart-full'); document.body.classList.remove('mv2-chart-lock'); setOpen(null); setTimeout(() => window.dispatchEvent(new Event('resize')), 0); };
  return open ? <button type="button" className="mv2-chart-close" onClick={close}><X size={20} aria-hidden="true"/> Close chart</button> : null;
}
