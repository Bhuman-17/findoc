import { Headphones, Sparkles, X } from 'lucide-react';
import {lazy,Suspense,useCallback,useRef,useState} from 'react';
import {readOffset,saveOffset,snapOffset} from './finDrag.mjs';
import FinStill from '../mascot/FinStill';
const FinMascot3D=lazy(()=>import('../mascot/FinMascot3D'));
import { useFin } from './FinProvider';

/** Navigation-independent Fin view. Rendered in the shell, even above ingest modals. */
export default function FinDock({ workspaceView, modalOpen, uploading, uploadMessage,
  loading, statusText, selectedDocument, comparison, onAsk, onTalk, active }) {
  const { finMood, finActivity, voice, voiceMode, voiceStatusText, finMinimized: chosen, setFinMinimized } = useFin();
  // Fin never covers a page: it starts minimized outside Ask FinDoc unless the user expanded it.
  const narrow = typeof window !== 'undefined' && window.matchMedia?.('(max-width: 1100px)').matches;
  const finMinimized = chosen ?? (narrow || workspaceView !== 'assistant');
  // Drag Fin anywhere; it snaps to the nearest side and remembers the spot (double-click resets).
  const KEY = 'findoc.fin.offset';
  const ref = useRef(null);
  const drag = useRef(null);
  const [offset, setOffset] = useState(() => readOffset(typeof window !== 'undefined' ? window.localStorage : null, KEY));
  const [dragging, setDragging] = useState(false);
  const onPointerDown = useCallback(e => {
    if (e.button !== 0 || e.target.closest('button, a, input, select, textarea')) return;
    drag.current = { px: e.clientX, py: e.clientY, ox: offset.x, oy: offset.y, moved: false };
    e.currentTarget.setPointerCapture?.(e.pointerId);
  }, [offset]);
  const onPointerMove = useCallback(e => {
    const d = drag.current; if (!d) return;
    const dx = e.clientX - d.px, dy = e.clientY - d.py;
    if (!d.moved && Math.hypot(dx, dy) < 4) return;
    d.moved = true; setDragging(true); setOffset({ x: d.ox + dx, y: d.oy + dy });
  }, []);
  const onPointerUp = useCallback(() => {
    const d = drag.current; drag.current = null; setDragging(false);
    if (!d?.moved || !ref.current) return;
    setOffset(current => {
      const next = snapOffset(current, ref.current.getBoundingClientRect(), { width: window.innerWidth, height: window.innerHeight });
      saveOffset(window.localStorage, KEY, next); return next;
    });
  }, []);
  const reset = useCallback(() => { setOffset({ x: 0, y: 0 }); saveOffset(window.localStorage, KEY, { x: 0, y: 0 }); }, []);
  return <div ref={ref} style={{ transform: `translate(${offset.x}px, ${offset.y}px)` }} onPointerDown={onPointerDown} onPointerMove={onPointerMove} onPointerUp={onPointerUp} onPointerCancel={onPointerUp} onDoubleClick={e => { if (!e.target.closest('button')) reset(); }}
    className={`fin-sidecar fin-draggable${dragging ? ' is-dragging' : ''} ${workspaceView === 'assistant' ? 'assistant-mode' : ''} ${modalOpen ? 'during-ingestion' : ''} ${finMinimized ? 'minimized' : ''}`} aria-label="Fin financial assistant" data-fin-state={finMood} data-fin-stage={finActivity.active?finActivity.stage:'finished'} data-fin-operation={finActivity.id||'none'}>
    <button className="fin-minimize" title={finMinimized ? 'Expand Fin' : 'Minimize Fin'} aria-label={finMinimized ? 'Expand Fin' : 'Minimize Fin'} onClick={() => setFinMinimized(!finMinimized)}>{finMinimized ? <span className="fin-mini-face"><FinStill mood={finMood}/></span> : <X size={14}/>}</button>
    <span className="fin-state-label" role="status">{finActivity.label}</span>
    <span className="fin-hint" aria-hidden="true">Drag me anywhere · double-click to reset</span>
    <Suspense fallback={<div className="fin-3d"><div className="fin-3d-stage" style={{width:240,height:240}}><FinStill mood={finMood}/></div></div>}><FinMascot3D mood={finMood} title={finActivity.label} caption={finActivity.caption} active={active&&!finMinimized} size={240} audioLevel={voice.audioLevel}/></Suspense>
    <div className="fin-sidecar-actions"><button className="fin-ask-shortcut" onClick={onAsk}><Sparkles size={17}/> Ask FinDoc</button><button className={`fin-talk-shortcut ${voiceMode ? 'active' : ''}`} title={voiceStatusText} disabled={!active} onClick={onTalk}><Headphones size={16}/>{voiceMode ? 'End voice' : 'Talk to Fin'}</button></div>
    <small>{uploading ? (uploadMessage || 'Reading your document…') : workspaceView === 'compare' && comparison ? `${comparison.left.company} vs ${comparison.right.company}` : `${selectedDocument?.company_name || 'Entire financial workspace'} · ${workspaceView}`}</small>
  </div>;
}
