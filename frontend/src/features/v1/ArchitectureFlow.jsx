// Admin → Architecture (AdminArchitecture): how a question flows through FinDoc, as an animated SVG.
// Moving dashes show direction; three dots trace a document question (RAG, teal), an Investment Board run (yellow) and
// a ranking question (SQL, blue). Paused while the browser tab is hidden or on "Pause"; static for reduced motion.
import { useEffect, useRef, useState } from 'react';
import { useReducedMotion } from './V1Parts.jsx';

const LANES = [
  ['CHAT', 'Explain, small talk', 'chat memory', 'var(--pg-c1)'],
  ['RAG', 'LlamaParse + OCR', 'BM25 + vectors + rerank', 'var(--pg-c2)'],
  ['SQL', 'Guarded NL2SQL', 'report tables as rows', 'var(--pg-c3)'],
  ['HYBRID', 'Documents + SQL', '+ live data merged', 'var(--pg-c4)'],
  ['LIVE DATA', 'Markets · FX · Gold', 'News · NSE prices', 'var(--pg-c5)'],
  ['BOARD', '12 agents · 21 skills', 'parallel waves', 'var(--pg-c2)'],
];
const DATA = [['Neon Postgres + pgvector', 'RLS on every table · role findoc_app'], ['Cloudflare R2', 'uploaded PDFs'],
  ['Upstash Redis', 'answer and data cache'], ['Model API', 'gpt-5.4-mini · embeddings']];
const LANE_X = i => 30 + i * 140;
const ORCH = [560, 222], CALC = [560, 400], CRITIC = [560, 478];
const lanePath = i => { const x = LANE_X(i) + 62; return `M${ORCH[0]} ${ORCH[1]} C ${ORCH[0]} 250, ${x} 245, ${x} 280`; };
const laneOut = i => { const x = LANE_X(i) + 62; return `M${x} 362 C ${x} 382, ${CALC[0]} 372, ${CALC[0]} ${CALC[1] - 22}`; };
const DOTS = [[1, 'var(--pg-c2)', 0], [5, '#FBBF24', 2], [2, 'var(--pg-c1)', 4]];   // lane, colour, start offset (s)

function Box({ x, y, w, h, title, sub, stroke = 'var(--a-line-2, #2A3E63)', fill = 'var(--a-panel)' }) {
  return <g>
    <rect x={x} y={y} width={w} height={h} rx="10" fill={fill} stroke={stroke} strokeWidth="1.5"/>
    <text x={x + w / 2} y={y + h / 2 - (sub ? 4 : -4)} textAnchor="middle" className="v1-arch-t">{title}</text>
    {sub && <text x={x + w / 2} y={y + h / 2 + 13} textAnchor="middle" className="v1-arch-s">{sub}</text>}
  </g>;
}

export async function svgToPng(svg, name) {
  if (!svg) return;
  const css = getComputedStyle(svg);
  const clone = svg.cloneNode(true);
  const box = svg.viewBox.baseVal;
  clone.setAttribute('xmlns', 'http://www.w3.org/2000/svg');
  clone.setAttribute('width', box.width); clone.setAttribute('height', box.height);
  clone.querySelectorAll('animateMotion,circle.v1-arch-dot').forEach(el => el.remove());
  clone.querySelectorAll('*').forEach(el => {
    for (const attr of ['fill', 'stroke']) {
      const v = el.getAttribute(attr);
      const m = v && v.match(/^var\((--[\w-]+)(?:,\s*([^)]+))?\)$/);
      if (m) el.setAttribute(attr, css.getPropertyValue(m[1]).trim() || m[2] || '#4C8DFF');
    }
  });
  const style = document.createElementNS('http://www.w3.org/2000/svg', 'style');
  style.textContent = `.v1-arch-t{font:600 13px Inter,sans-serif;fill:${css.getPropertyValue('--a-text') || '#E6EDF7'}}.v1-arch-s{font:11px Inter,sans-serif;fill:${css.getPropertyValue('--a-muted') || '#A9B8CF'}}.v1-arch-k{font:700 12px Inter,sans-serif;letter-spacing:.06em}`;
  clone.prepend(style);
  const url = URL.createObjectURL(new Blob([new XMLSerializer().serializeToString(clone)], { type: 'image/svg+xml' }));
  const img = new Image();
  await new Promise((res, rej) => { img.onload = res; img.onerror = rej; img.src = url; });
  const c = document.createElement('canvas'); c.width = box.width * 2; c.height = box.height * 2;
  const ctx = c.getContext('2d'); ctx.fillStyle = css.getPropertyValue('--a-bg').trim() || '#0A1120'; ctx.fillRect(0, 0, c.width, c.height);
  ctx.scale(2, 2); ctx.drawImage(img, 0, 0); URL.revokeObjectURL(url);
  const a = document.createElement('a'); a.href = c.toDataURL('image/png'); a.download = `${name}.png`; a.click();
}

export default function ArchitectureFlow({ provider }) {
  const providerTitle = provider === 'openai' ? 'OpenAI direct' : provider === 'azure' ? 'Azure OpenAI' : 'Model API';
  const reduced = useReducedMotion();
  const [playing, setPlaying] = useState(!reduced);
  const [hidden, setHidden] = useState(typeof document !== 'undefined' && document.visibilityState === 'hidden');
  const svg = useRef(null);
  useEffect(() => { const on = () => setHidden(document.visibilityState === 'hidden'); document.addEventListener('visibilitychange', on); return () => document.removeEventListener('visibilitychange', on); }, []);
  const moving = playing && !hidden && !reduced;
  useEffect(() => { const el = svg.current; if (!el?.pauseAnimations) return; if (moving) el.unpauseAnimations(); else el.pauseAnimations(); }, [moving]);
  return (
    <section className="v1-card v1-arch" aria-label="How a question flows through FinDoc">
      <div className="v1-row v1-between">
        <h2 className="v1-card-title">How a question flows through FinDoc</h2>
        <div className="v1-row">
          <button type="button" className="v1-chip" aria-pressed={moving} disabled={reduced} onClick={() => setPlaying(true)}>Animate</button>
          <button type="button" className="v1-chip" aria-pressed={!moving} onClick={() => setPlaying(false)}>Pause</button>
          <button type="button" className="v1-chip" onClick={() => svgToPng(svg.current, 'FinDoc architecture')}>Download PNG</button>
        </div>
      </div>
      <svg ref={svg} className={`v1-arch-svg ${moving ? 'v1-flow-on' : ''}`} viewBox="0 0 1120 620" role="img"
        aria-label="Users sign in through the React app on Vercel with Auth0; the FastAPI orchestrator sends each question to one lane (chat, documents, SQL, hybrid, live data or the Investment Board); a deterministic calculator, guardrails and the critic check the answer, which streams back and is traced in Langfuse.">
        <defs><marker id="v1-arrow" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M0 0 L10 5 L0 10 z" fill="var(--v1-blue, #2F6FEB)"/></marker></defs>
        <g className="v1-arch-edges" fill="none" stroke="var(--v1-blue, #2F6FEB)" strokeWidth="1.6" markerEnd="url(#v1-arrow)">
          <path d="M560 64 L560 88"/><path d="M560 132 L560 168"/>
          {LANES.map((_, i) => <path key={`in${i}`} d={lanePath(i)}/>)}
          {LANES.map((_, i) => <path key={`out${i}`} d={laneOut(i)}/>)}
          <path d={`M560 422 L560 ${CRITIC[1] - 22}`}/>
          <path d="M560 500 C 560 520, 330 515, 330 540"/><path d="M560 500 C 560 520, 790 515, 790 540"/>
          <path d="M710 196 L880 196" stroke="var(--pg-c2)"/>
        </g>
        <Box x={430} y={20} w={260} h={44} title="Analyst · Reviewer · Admin" sub="signed in with Auth0"/>
        <Box x={430} y={88} w={260} h={44} title="React app on Vercel + Auth0 RBAC" sub="roles from token · streaming UI"/>
        <Box x={410} y={170} w={300} h={52} title="FastAPI orchestrator · LangGraph" sub="planner → specialists → compose → critic" stroke="var(--v1-blue, #2F6FEB)"/>
        {LANES.map(([k, a, b, c], i) => <g key={k}>
          <rect x={LANE_X(i)} y={280} width={125} height={82} rx="10" fill="var(--a-panel)" stroke={c} strokeWidth="1.5"/>
          <text x={LANE_X(i) + 62} y={305} textAnchor="middle" className="v1-arch-k" fill={c}>{k}</text>
          <text x={LANE_X(i) + 62} y={327} textAnchor="middle" className="v1-arch-s">{a}</text>
          <text x={LANE_X(i) + 62} y={343} textAnchor="middle" className="v1-arch-s">{b}</text>
        </g>)}
        <Box x={360} y={378} w={400} h={44} title="Deterministic calculator + guardrails + evidence ledger" sub="numbers computed in code · policy and safety checks" stroke="#FBBF24"/>
        <Box x={360} y={456} w={400} h={44} title="Critic → streamed answer" sub="text · charts · page citations · memo" stroke="var(--pg-c2)"/>
        <Box x={200} y={540} w={260} h={44} title="Langfuse" sub="tracing · evaluation · SLO scorecard"/>
        <Box x={660} y={540} w={260} h={44} title="Human review + exports" sub="hand-off queue · PDF reports"/>
        <text x={890} y={160} className="v1-arch-k" fill="var(--a-muted)">DATA AND MODELS</text>
        {DATA.map(([t, s], i) => <Box key={t} x={890} y={172 + i * 58} w={215} h={48} title={t === 'Model API' ? providerTitle : t} sub={s}/>)}
        {!reduced && DOTS.map(([lane, colour, begin]) => <circle key={lane} className="v1-arch-dot" r="5" fill={colour}>
          <animateMotion dur="6s" begin={`${begin}s`} repeatCount="indefinite"
            path={`${lanePath(lane)} ${laneOut(lane).replace(/^M/, 'L')} L ${CRITIC[0]} ${CRITIC[1]}`}/>
        </circle>)}
      </svg>
      <p className="v1-note">Moving dashes show the direction of each request. The coloured dots trace three example questions: a document question (RAG, teal), an Investment Board run (yellow) and a ranking question (SQL, blue). Motion stops for users who turn off animations.</p>
    </section>
  );
}
