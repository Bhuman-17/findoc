import { BrandMark, Wordmark } from './BrandMark';
import { useEffect, useMemo } from 'react';
import './login-d.css';

// Sign-in page, design "D · Combined" (dark is the default; light only when the user chose light).
// Auth is unchanged: the button calls the existing Auth0 loginWithRedirect.
const STEPS = [
  ['1 · YOU ASK', 'Any finance question', '“Compare HDFC Bank and ICICI Bank”'],
  ['2 · FIN PLANS', 'Picks the specialists', 'And remembers your chat.'],
  ['3 · AGENTS WORK', 'Live data, news, files', 'Side by side, in seconds.'],
  ['4 · CRITIC CHECKS', 'Numbers vs sources', 'Unsure answers go to a human.'],
  ['5 · YOU GET', 'Answer, chart, sources', 'Short and clear.'],
];
const ICONS = {
  prices: <><path d="M3 17l6-6 4 4 8-8"/><path d="M14 7h7v7"/></>,
  funds: <><circle cx="12" cy="12" r="9"/><path d="M12 7v10M9 9.5h4.5a2 2 0 0 1 0 4H9"/></>,
  company: <><path d="M4 21V9l8-5 8 5v12"/><path d="M9 21v-6h6v6"/></>,
  news: <><path d="M4 5h13v14H6a2 2 0 0 1-2-2z"/><path d="M17 9h3v8a2 2 0 0 1-2 2"/><path d="M8 9h5M8 13h5"/></>,
  docs: <><path d="M14 3H6a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V9z"/><path d="M14 3v6h6"/></>,
  calc: <><rect x="5" y="3" width="14" height="18" rx="2"/><path d="M8 7h8M8 11h2M12 11h2M8 15h2M12 15h2M16 11v4"/></>,
  board: <><circle cx="9" cy="8" r="3"/><circle cx="17" cy="9" r="2.5"/><path d="M3 20c0-3.3 2.7-6 6-6s6 2.7 6 6"/><path d="M15 15c3 0 6 2 6 5"/></>,
  portfolio: <><path d="M21 12a9 9 0 1 1-9-9v9z"/><path d="M15 3.5A9 9 0 0 1 20.5 9H15z"/></>,
};
const CAPS = [
  ['prices', 'Live prices & charts', 'NSE/BSE stocks, Nifty, Sensex, gold, USD/INR.'],
  ['funds', 'Mutual funds', 'NAVs, SIPs and fund comparisons.'],
  ['company', 'Company deep-dives', 'P/E, growth, margins and risks.'],
  ['news', 'Market news', 'What moved today, and why.'],
  ['docs', 'Your documents', 'Upload a report; answers cite the page.'],
  ['calc', 'Calculators', 'SIP, EMI, CAGR and FD, with the formula.'],
  ['board', 'Investment Board', 'AI specialists debate; a manager gives the verdict.', true],
  ['portfolio', 'Portfolio check', 'Concentration, rebalancing and risk fit.'],
];
const ASK = ['What is Infosys trading at?', 'Show the 1 year chart of TCS', 'EMI on a ₹20 lakh loan at 9% for 20 years'];

const Icon = ({ children, size = 18 }) => <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">{children}</svg>;

function FinBot() {
  return <svg className="ld-bot" width="96" height="114" viewBox="0 0 200 236" aria-hidden="true">
    <line x1="100" y1="10" x2="100" y2="34" className="b-ant" strokeWidth="4"/>
    <circle cx="100" cy="10" r="7" className="b-acc"/>
    <rect x="44" y="32" width="112" height="86" rx="40" className="b-shell"/>
    <rect x="58" y="50" width="84" height="50" rx="25" className="b-face"/>
    <circle cx="82" cy="73" r="10" fill="#6FB2FF"/><circle cx="118" cy="73" r="10" fill="#6FB2FF"/>
    <path d="M88 90 Q100 98 112 90" stroke="#6FB2FF" strokeWidth="3" fill="none" strokeLinecap="round"/>
    <rect x="30" y="64" width="14" height="28" rx="7" fill="#C9D6EA"/><rect x="156" y="64" width="14" height="28" rx="7" fill="#C9D6EA"/>
    <rect x="62" y="124" width="76" height="66" rx="28" className="b-shell"/>
    <circle cx="100" cy="154" r="13" fill="none" className="b-ring" strokeWidth="4"/>
    <rect x="40" y="130" width="16" height="44" rx="8" fill="#DCE5F2" transform="rotate(14 48 152)"/>
    <rect x="144" y="130" width="16" height="44" rx="8" fill="#DCE5F2" transform="rotate(-14 152 152)"/>
    <rect x="76" y="194" width="16" height="32" rx="8" fill="#DCE5F2"/><rect x="108" y="194" width="16" height="32" rx="8" fill="#DCE5F2"/>
  </svg>;
}

export function LoginScreen({ auth }) {
  // Signed out: the next visit (or new tab) plays the boot animation again (index.html).
  useEffect(() => { try { window.localStorage.removeItem('findoc.signedIn'); } catch { /* storage blocked */ } }, []);
  const theme = useMemo(() => {
    try { return window.localStorage.getItem('findoc.theme') === 'light' ? 'light' : 'dark'; } catch { return 'dark'; }
  }, []);
  return (
    <div className={`login-d ${theme}`}>
      <aside className="ld-side" aria-labelledby="login-heading">
        <div className="ld-brand">
          <BrandMark size={40}/>
          <Wordmark className="ld-name"/>
        </div>
        <div className="ld-hero">
          <FinBot/>
          <h1 id="login-heading">Your AI analyst for Indian markets.</h1>
          <p className="ld-sub">One question, a team of AI specialists behind it. Every answer comes with a chart and its sources.</p>
          <button type="button" className="ld-signin" onClick={() => auth.loginWithRedirect()}>
            <Icon><path d="M15 3h4a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2h-4"/><path d="M10 17l5-5-5-5"/><path d="M15 12H3"/></Icon>Sign in
          </button>
          <div className="ld-secure"><Icon size={16}><rect x="4" y="11" width="16" height="10" rx="2"/><path d="M8 11V7a4 4 0 0 1 8 0v4"/></Icon>Secured by Auth0 · no account? Ask the admin for an invite.</div>
        </div>
        <p className="ld-disclaimer">FinDoc is AI and can make mistakes. Check important figures before acting. Not investment advice.</p>
      </aside>

      <main className="ld-main">
        <section aria-labelledby="ld-how">
          <h2 id="ld-how" className="ld-lbl">HOW FIN ANSWERS</h2>
          <ol className="ld-steps">
            {STEPS.map(([n, t, d], i) => <li key={n} className={`ld-step${i === STEPS.length - 1 ? ' hi' : ''}`}>
              <span className="ld-num" aria-hidden="true">{i + 1}</span><span className="sn">{n}</span><p className="st">{t}</p><p className="sd">{d}</p>
              {i < STEPS.length - 1 && <span className="ld-arrow" aria-hidden="true"><Icon><path d="M5 12h14M13 6l6 6-6 6"/></Icon></span>}
            </li>)}
          </ol>
        </section>
        <section aria-labelledby="ld-can">
          <h2 id="ld-can" className="ld-lbl">WHAT FIN CAN DO</h2>
          <ul className="ld-caps">
            {CAPS.map(([icon, t, d, hi]) => <li key={t} className={`ld-cap${hi ? ' hi' : ''}`}>
              <span className="ico"><Icon>{ICONS[icon]}</Icon></span><span><span className="ct">{t}</span><span className="cd">{d}</span></span>
            </li>)}
          </ul>
        </section>
        <section aria-labelledby="ld-try">
          <h2 id="ld-try" className="ld-lbl">TRY ASKING</h2>
          <ul className="ld-ask">{ASK.map(q => <li key={q}>{q}</li>)}</ul>
        </section>
      </main>
    </div>
  );
}

export default LoginScreen;
