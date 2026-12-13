// FinDoc logo, Option 3 "f + trend" (design canvas "Logo options", 2026-11-13): an f whose crossbar is a
// rising trend arrow. Three drawings, as on the canvas: full (40 px and up), 32 px and 16 px.
import './brand.css';

const FULL = <>
  <rect width="64" height="64" rx="16" fill="var(--brand-tile, #0B1424)"/>
  <rect x="1" y="1" width="62" height="62" rx="15" fill="none" stroke="#2F6FEB" strokeWidth="2"/>
  <path d="M27 52 V24 C27 17 31 13 38 13 H42" fill="none" stroke="#FFFFFF" strokeWidth="7" strokeLinecap="round"/>
  <polyline points="15,38 25,33 33,36 47,25" fill="none" stroke="#2DD4BF" strokeWidth="4.5" strokeLinecap="round" strokeLinejoin="round"/>
  <path d="M40 24 H48 V32" fill="none" stroke="#2DD4BF" strokeWidth="4.5" strokeLinecap="round" strokeLinejoin="round"/>
</>;
const MID = <>
  <rect width="64" height="64" rx="16" fill="var(--brand-tile, #0B1424)"/>
  <path d="M27 52 V24 C27 17 31 13 38 13 H42" fill="none" stroke="#FFFFFF" strokeWidth="8" strokeLinecap="round"/>
  <polyline points="15,38 25,33 33,36 47,25" fill="none" stroke="#2DD4BF" strokeWidth="5.5" strokeLinecap="round" strokeLinejoin="round"/>
</>;
const TINY = <>
  <rect width="64" height="64" rx="16" fill="var(--brand-tile, #0B1424)"/>
  <path d="M27 54 V24 C27 16 31 12 38 12 H44" fill="none" stroke="#FFFFFF" strokeWidth="10" strokeLinecap="round"/>
  <polyline points="13,40 25,34 33,37 49,24" fill="none" stroke="#2DD4BF" strokeWidth="8" strokeLinecap="round" strokeLinejoin="round"/>
</>;

export function BrandMark({ size = 40, title }) {
  const art = size >= 40 ? FULL : size >= 24 ? MID : TINY;
  return <svg className="brand-mark-svg" width={size} height={size} viewBox="0 0 64 64"
              role={title ? 'img' : undefined} aria-label={title || undefined} aria-hidden={title ? undefined : 'true'}>{art}</svg>;
}

// "Fin" + "Doc": Doc in teal, #5EEAD4 on dark and #0F766E on light (set in brand.css by the theme).
export function Wordmark({ className = '' }) {
  return <span className={`brand-wordmark ${className}`.trim()}>Fin<span className="brand-doc">Doc</span></span>;
}

export default function BrandLockup({ size = 32, className = '' }) {
  return <span className={`brand-lockup ${className}`.trim()}><BrandMark size={size}/><Wordmark/></span>;
}
