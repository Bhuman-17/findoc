// v1 HistoryPanel: sticky panel with a fixed header (title, + New, search); only the list scrolls. Groups Today /
// This week / Older (pinned first), "Load older (n)" paging, and a ⋯ menu per item: rename, pin, download PDF, delete.
// Below 900 px it hides behind a "History" button that opens a full-height sheet.
import { useCallback, useEffect, useRef, useState } from 'react';
import { MoreHorizontal, Plus, Search, X, History as HistoryIcon, Pin } from 'lucide-react';
import { deleteHistoryV1, downloadHistoryPdfV1, listHistoryV1, updateHistoryV1 } from '../../services/api';
import { groupHistory, whenLabel } from './v1Data.mjs';

function ItemMenu({ item, source, onChanged, onDeleted, onRename }) {
  const [open, setOpen] = useState(false);
  const [confirm, setConfirm] = useState(false);
  const [busy, setBusy] = useState(false);
  const wrap = useRef(null);
  useEffect(() => {
    if (!open) return undefined;
    const close = e => { if (wrap.current && !wrap.current.contains(e.target)) { setOpen(false); setConfirm(false); } };
    document.addEventListener('mousedown', close);
    return () => document.removeEventListener('mousedown', close);
  }, [open]);
  const act = async fn => { setBusy(true); try { await fn(); } catch (e) { window.alert(e.message); } finally { setBusy(false); } };
  return (
    <div className="v1h-menu-wrap" ref={wrap} onKeyDown={e => { if (e.key === 'Escape') { setOpen(false); setConfirm(false); } }}>
      <button type="button" className="v1h-more" aria-label={`More actions for ${item.title}`} aria-haspopup="menu" aria-expanded={open}
        onClick={e => { e.stopPropagation(); setOpen(v => !v); setConfirm(false); }}><MoreHorizontal size={16} aria-hidden="true"/></button>
      {open && <div className="v1h-menu" role="menu" onClick={e => e.stopPropagation()}>
        {!confirm ? <>
          <button role="menuitem" type="button" disabled={busy} onClick={() => { setOpen(false); onRename(item); }}>Rename</button>
          <button role="menuitem" type="button" disabled={busy}
            onClick={() => act(async () => { await updateHistoryV1(source, item.id, { pinned: !item.pinned }); setOpen(false); onChanged(); })}>
            {item.pinned ? 'Unpin' : 'Pin to top'}</button>
          <button role="menuitem" type="button" disabled={busy}
            onClick={() => act(async () => { await downloadHistoryPdfV1(source, item.id, item.title); setOpen(false); })}>Download PDF</button>
          <button role="menuitem" type="button" className="danger" disabled={busy} onClick={() => setConfirm(true)}>Delete</button>
        </> : <div className="v1h-confirm" role="alertdialog" aria-label="Confirm delete">
          <p>Delete “{item.title}”? This cannot be undone.</p>
          <div>
            <button type="button" className="danger" autoFocus disabled={busy}
              onClick={() => act(async () => { await deleteHistoryV1(source, item.id); setOpen(false); onDeleted(item); })}>Delete</button>
            <button type="button" disabled={busy} onClick={() => setConfirm(false)}>Cancel</button>
          </div>
        </div>}
      </div>}
    </div>
  );
}

export default function HistoryPanel({ source, title, newLabel = '+ New', onNew, activeId, onOpen, onDeleted, refreshKey = 0, pageSize = 20,
  emptyText = 'Nothing saved yet.', className = '', footer = null }) {
  const [items, setItems] = useState([]);
  const [cursor, setCursor] = useState(null);
  const [remaining, setRemaining] = useState(0);
  const [query, setQuery] = useState('');
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');
  const [renaming, setRenaming] = useState(null);
  const [draft, setDraft] = useState('');
  const [sheet, setSheet] = useState(false);
  const seq = useRef(0);
  // Mobile v2: the page header's History button opens this panel as a drawer (same panel, same actions).
  useEffect(() => {
    const onOpenSheet = e => { if (e.detail?.source === source) setSheet(true); };
    window.addEventListener('findoc:history', onOpenSheet);
    return () => window.removeEventListener('findoc:history', onOpenSheet);
  }, [source]);

  const load = useCallback(async ({ more = false } = {}) => {
    const mine = ++seq.current;
    setLoading(true); setError('');
    try {
      const data = await listHistoryV1(source, { limit: pageSize, cursor: more ? cursor : null, q: query.trim() });
      if (mine !== seq.current) return;
      setItems(prev => (more ? [...prev, ...data.items] : data.items));
      setCursor(data.next_cursor); setRemaining(data.remaining || 0);
    } catch (e) {
      if (mine === seq.current) setError(e.message || 'Could not load the history.');
    } finally {
      if (mine === seq.current) setLoading(false);
    }
  }, [source, pageSize, cursor, query]);

  // Reload on a new result, a different page or a new search (debounced).
  useEffect(() => { const t = setTimeout(() => load(), query ? 250 : 0); return () => clearTimeout(t); }, [source, refreshKey, query]); // eslint-disable-line react-hooks/exhaustive-deps

  const saveRename = async () => {
    const name = draft.trim();
    if (!renaming || !name) { setRenaming(null); return; }
    try { await updateHistoryV1(source, renaming.id, { title: name }); setRenaming(null); load(); } catch (e) { window.alert(e.message); }
  };
  const open = item => { setSheet(false); onOpen?.(item); };
  const groups = groupHistory(items);

  return (
    <>
      <button type="button" className="v1h-sheet-btn" aria-expanded={sheet} onClick={() => setSheet(true)}>
        <HistoryIcon size={15} aria-hidden="true"/> History</button>
      <aside className={`v1h-panel ${sheet ? 'v1h-open' : ''} ${className}`} aria-label={title}
        onKeyDown={e => { if (e.key === 'Escape' && sheet && !renaming) setSheet(false); }}>
        <div className="v1h-head">
          <div className="v1h-title-row">
            <h2>{title}</h2>
            <div className="v1h-head-actions">
              {onNew && <button type="button" className="v1h-new" onClick={() => { setSheet(false); onNew(); }}>
                <Plus size={13} aria-hidden="true"/>{newLabel.replace(/^\+\s*/, '')}</button>}
              <button type="button" className="v1h-close" aria-label="Close history" onClick={() => setSheet(false)}><X size={16} aria-hidden="true"/></button>
            </div>
          </div>
          <label className="v1h-search">
            <Search size={14} aria-hidden="true"/>
            <span className="sr-only">Search {title}</span>
            <input type="search" placeholder="Search by name or date" value={query} onChange={e => setQuery(e.target.value)}/>
          </label>
        </div>
        <div className="v1h-list" role="list" aria-busy={loading}>
          {error && <p className="v1h-note" role="alert">{error} <button type="button" className="v1h-link" onClick={() => load()}>Retry</button></p>}
          {!error && !loading && !items.length && <p className="v1h-note">{query ? 'No match.' : emptyText}</p>}
          {groups.map(g => <div key={g.label} className="v1h-group" role="group" aria-label={g.label}>
            <h3>{g.label}</h3>
            {g.items.map(item => <div role="listitem" key={item.id} className={`v1h-item ${activeId === item.id ? 'active' : ''}`}>
              {renaming?.id === item.id
                ? <form className="v1h-rename" onSubmit={e => { e.preventDefault(); saveRename(); }}>
                    <label className="sr-only" htmlFor={`v1h-rn-${item.id}`}>New name</label>
                    <input id={`v1h-rn-${item.id}`} autoFocus value={draft} maxLength={160} onChange={e => setDraft(e.target.value)}
                      onKeyDown={e => { if (e.key === 'Escape') setRenaming(null); }} onBlur={saveRename}/>
                  </form>
                : <button type="button" className="v1h-open" aria-current={activeId === item.id ? 'true' : undefined} onClick={() => open(item)}>
                    <span className="v1h-item-title">{item.pinned && <Pin size={11} aria-label="Pinned"/>}{item.title}</span>
                    <span className="v1h-item-sub">{[whenLabel(item.created_at), item.subtitle].filter(Boolean).join(' · ')}</span>
                  </button>}
              <ItemMenu item={item} source={source} onChanged={() => load()} onDeleted={it => { load(); onDeleted?.(it); }}
                onRename={it => { setRenaming(it); setDraft(it.title); }}/>
            </div>)}
          </div>)}
          {remaining > 0 && <button type="button" className="v1h-older" disabled={loading} onClick={() => load({ more: true })}>
            {loading ? 'Loading…' : `Load older (${remaining})`}</button>}
        </div>
        {footer && <div className="v1h-footer">{footer}</div>}
      </aside>
      {sheet && <div className="v1h-scrim" aria-hidden="true" onClick={() => setSheet(false)}/>}
    </>
  );
}
