import {EXPR} from './finAppearance';
/** A code-native Fin fallback keeps the same face, headphones, core and body. */
export default function FinStill({mood}) {
  const color=EXPR[mood]?.glow||EXPR.idle.glow;
  const concerned=['error','cautious','unable_to_find','confused'].includes(mood);
  const eyeHeight=['reading','calculating','verifying'].includes(mood)?7:11;
  return <svg viewBox="0 0 200 240" aria-hidden="true" className="fin-still">
    <ellipse cx="100" cy="229" rx="48" ry="5" fill="#12283c" opacity=".12"/>
    <path d="M48 59a52 52 0 0 1 104 0" fill="none" stroke="#23415a" strokeWidth="6"/>
    <path d="M78 187v23m44-23v23" stroke="#c7d5e1" strokeWidth="15" strokeLinecap="round"/>
    <path d="M75 218h14m25 0h14" stroke="#203a58" strokeWidth="12" strokeLinecap="round"/>
    <path d="M64 146l-13 37m85-37l13 37" stroke="#bacbd8" strokeWidth="13" strokeLinecap="round"/>
    <path d="M51 181v9m98-9v9" stroke="#27435c" strokeWidth="14" strokeLinecap="round"/>
    <rect x="67" y="127" width="66" height="67" rx="30" fill="#d9e5ed" stroke="#91aabd" strokeWidth="1.5"/>
    <circle cx="100" cy="157" r="12" fill="#12283c"/><circle cx="100" cy="157" r="7" fill="none" stroke={color} strokeWidth="3"/>
    <rect x="40" y="45" width="120" height="89" rx="40" fill="#e9f1f6" stroke="#91aabd" strokeWidth="1.5"/>
    <rect x="49" y="62" width="102" height="59" rx="25" fill="#0a1a2c"/>
    <rect x="28" y="66" width="15" height="38" rx="7" fill="#b3c5d1"/><rect x="157" y="66" width="15" height="38" rx="7" fill="#b3c5d1"/>
    <path d="M33 72v26m134-26v26" stroke={color} strokeWidth="3" strokeLinecap="round"/>
    <ellipse cx="77" cy="84" rx="10" ry={eyeHeight} fill={color}/><ellipse cx="123" cy="84" rx="10" ry={eyeHeight} fill={color}/>
    <path d={concerned?'M91 108q9-8 18 0':'M90 104q10 10 20 0'} fill="none" stroke={color} strokeWidth="3" strokeLinecap="round"/>
    <path d="M100 45V31" stroke="#91aabd" strokeWidth="3"/><circle cx="100" cy="28" r="4" fill={color}/>
  </svg>;
}
