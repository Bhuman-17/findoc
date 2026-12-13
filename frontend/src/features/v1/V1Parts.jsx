// v1 shared components (MASTER RUN 4, 1.1 and 1.8): SplitLayout, Tabs, PageChip, StageProgress, AgentsLine and the
// motion helpers (Reveal, CountUp, useInView, useReducedMotion). Motion rules live in v1Data.mjs.
import { useEffect, useId, useRef, useState } from 'react';
import { Check, ChevronDown } from 'lucide-react';
import { MOTION, agentsSummary, chartMotion, pageChipText, shouldAnimate, stageSteps } from './v1Data.mjs';

export function useReducedMotion() {
  const query = '(prefers-reduced-motion: reduce)';
  const [reduced, setReduced] = useState(() => typeof window !== 'undefined' && !!window.matchMedia?.(query).matches);
  useEffect(() => {
    const m = window.matchMedia?.(query);
    if (!m) return undefined;
    const on = () => setReduced(m.matches);
    m.addEventListener?.('change', on);
    return () => m.removeEventListener?.('change', on);
  }, []);
  return reduced;
}

/** True once the element has scrolled into view (then stays true: entrance motion plays once). */
export function useInView(ref, { rootMargin = '0px 0px -10% 0px' } = {}) {
  const [seen, setSeen] = useState(false);
  useEffect(() => {
    if (seen || !ref.current) return undefined;
    if (typeof IntersectionObserver === 'undefined') { setSeen(true); return undefined; }
    const io = new IntersectionObserver(entries => { if (entries.some(e => e.isIntersecting)) { setSeen(true); io.disconnect(); } }, { rootMargin });
    io.observe(ref.current);
    return () => io.disconnect();
  }, [ref, seen, rootMargin]);
  return seen;
}

/** Card entrance: fade up once when scrolled into view; `index` staggers siblings. No motion when reduced/streaming. */
export function Reveal({ as: Tag = 'div', index = 0, streaming = false, className = '', children, ...rest }) {
  const ref = useRef(null);
  const reduced = useReducedMotion();
  const seen = useInView(ref);
  const [still] = useState(() => !shouldAnimate({ reduced, streaming }));
  const style = still ? undefined : { '--v1-delay': `${Math.min(index, 8) * MOTION.stagger}ms` };
  return <Tag ref={ref} className={`${className} ${still ? '' : seen ? 'v1-reveal v1-in' : 'v1-reveal'}`.trim()} style={style} {...rest}>{children}</Tag>;
}

/** KPI number counting up once (text stays exact: the final string is rendered as soon as the count ends). */
export function CountUp({ value, format = v => String(v), streaming = false }) {
  const ref = useRef(null);
  const reduced = useReducedMotion();
  const seen = useInView(ref);
  const target = typeof value === 'number' && Number.isFinite(value) ? value : null;
  const [shown, setShown] = useState(() => (target == null || !shouldAnimate({ reduced, streaming }) ? value : 0));
  const played = useRef(false);
  useEffect(() => {
    if (target == null || reduced || streaming) { setShown(value); return undefined; }
    if (!seen || played.current) return undefined;
    played.current = true;
    const t0 = performance.now();
    let raf;
    const tick = t => {
      const p = Math.min(1, (t - t0) / MOTION.duration);
      const eased = 1 - (1 - p) ** 3;
      setShown(p < 1 ? target * eased : target);
      if (p < 1) raf = requestAnimationFrame(tick);
    };
    raf = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(raf);
  }, [seen, target, reduced, streaming, value]);
  return <span ref={ref}>{target == null ? String(value ?? '—') : format(shown)}</span>;
}

/** 70 / 30 on desktop (result left, history right), stacked on narrow screens. `side` may be null. */
export function SplitLayout({ children, side, className = '', label }) {
  return (
    <div className={`v1-split ${side ? '' : 'v1-split-full'} ${className}`.trim()}>
      <section className="v1-split-main" aria-label={label}>{children}</section>
      {side && <div className="v1-split-side">{side}</div>}
    </div>
  );
}

/** Accessible tabs: arrow keys move between tabs; only the active panel renders. tabs = [{id, label, render}] */
export function Tabs({ tabs, value, onChange, label }) {
  const base = useId();
  const refs = useRef({});
  const list = (tabs || []).filter(Boolean);
  const active = list.find(t => t.id === value) || list[0];
  const move = (dir) => {
    const i = list.findIndex(t => t.id === active.id);
    const next = list[(i + dir + list.length) % list.length];
    onChange(next.id);
    refs.current[next.id]?.focus();
  };
  if (!active) return null;
  return (
    <div className="v1-tabs">
      <div className="v1-tablist" role="tablist" aria-label={label}
        onKeyDown={e => { if (e.key === 'ArrowRight') { e.preventDefault(); move(1); } if (e.key === 'ArrowLeft') { e.preventDefault(); move(-1); } }}>
        {list.map(t => <button key={t.id} type="button" role="tab" id={`${base}-${t.id}`} ref={el => { refs.current[t.id] = el; }}
          aria-selected={t.id === active.id} aria-controls={`${base}-${t.id}-panel`} tabIndex={t.id === active.id ? 0 : -1}
          className={t.id === active.id ? 'active' : ''} onClick={() => onChange(t.id)}>{t.label}</button>)}
      </div>
      <div role="tabpanel" id={`${base}-${active.id}-panel`} aria-labelledby={`${base}-${active.id}`} className="v1-tabpanel">{active.render()}</div>
    </div>
  );
}

/** Page-number citation tag ("p. 4"); clickable when onOpen is given. */
export function PageChip({ page, image = false, table = false, onOpen, title }) {
  const text = pageChipText(page, { image, table });
  if (!text) return null;
  const label = title || `Source: page ${page}${image ? ', value read from a chart image' : ''}`;
  return onOpen
    ? <button type="button" className="v1-page-chip" aria-label={label} onClick={() => onOpen(page)}>{text}</button>
    : <span className="v1-page-chip" title={label}>{text}</span>;
}

/** Working steps while an answer streams: ✓ done → ● active → upcoming, with a shimmer line. Driven by stage events. */
export function StageProgress({ events, planned, label = 'Working' }) {
  const steps = stageSteps(events, planned);
  if (!steps.length) return null;
  return (
    <div className="v1-stage" role="status" aria-live="polite" aria-label={label}>
      <ol className="v1-stage-steps">
        {steps.map(s => <li key={s.label} className={`v1-step v1-step-${s.state}`}>
          {s.state === 'done' && <Check size={12} aria-hidden="true"/>}
          {s.state === 'active' && <span className="v1-live-dot" aria-hidden="true"/>}
          <span>{s.label}</span>
          {s.state === 'active' && <span className="sr-only"> (in progress)</span>}
        </li>)}
      </ol>
      <div className="v1-shimmer" aria-hidden="true"><span/><span/></div>
    </div>
  );
}

/** Agents line: the live list while working; folded "✓ Done by N agents · time · names · Show steps ▾" when done. */
export function AgentsLine({ agents = [], steps = [], seconds, done, extra = '', working }) {
  const [open, setOpen] = useState(false);
  const panel = useId();
  const sum = agentsSummary(agents, seconds, extra);
  if (!done) {
    return (
      <div className="v1-agents v1-agents-live" role="status" aria-live="polite">
        <span className="v1-live-dot" aria-hidden="true"/>
        <strong>{working || `Working · ${sum.count} agent${sum.count === 1 ? '' : 's'}`}</strong>
        <span className="v1-agents-names">{sum.names}</span>
      </div>
    );
  }
  return (
    <div className="v1-agents">
      <div className="v1-agents-row">
        <Check size={15} className="v1-agents-check" aria-hidden="true"/>
        <strong>{sum.head}</strong>
        <span className="v1-agents-names" title={sum.names}>{sum.names}</span>
        {steps.length > 0 && <button type="button" className="v1-btn v1-btn-sm" aria-expanded={open} aria-controls={panel} onClick={() => setOpen(v => !v)}>
          {open ? 'Hide steps' : 'Show steps'} <ChevronDown size={13} aria-hidden="true" className={open ? 'v1-rot' : ''}/></button>}
      </div>
      {open && <ol id={panel} className="v1-agents-steps">
        {steps.map((s, i) => <li key={i}><b>{s.agent_name || s.agent}</b> {s.text}</li>)}
      </ol>}
    </div>
  );
}

/** Chart entrance props under the shared rules: `anim(points)` turns the entrance off above 200 points,
 *  for reduced motion and while a response streams. */
export function useChartAnim({ streaming = false } = {}) {
  const reduced = useReducedMotion();
  return points => chartMotion({ reduced, streaming, points: points || 0 });
}
