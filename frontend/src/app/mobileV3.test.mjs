// Mobile v3 guards: desktop untouched, boot splash behaviour, sign-in scroll, one-icon header, one source card.
// Offline, no browser: the splash controller from index.html runs in a node vm with a tiny fake DOM and clock.
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';
import vm from 'node:vm';
import { sourceCard } from '../features/chat/answerText.mjs';

const read = rel => readFileSync(new URL(rel, import.meta.url), 'utf8');
const css = read('./styles/mobile-v3.css').replace(/\/\*[\s\S]*?\*\//g, '');
const html = read('../../index.html');
const chrome = read('./MobileChrome.jsx');
const shell = read('./WorkspaceApp.jsx');
const main = read('../main.jsx');
const login = read('./LoginScreen.jsx');
const panels = read('../features/admin/AdminPanels.jsx');

function topLevelBlocks(text) {
  const out = []; let depth = 0, start = 0;
  for (let i = 0; i < text.length; i++) {
    if (text[i] === '{') { if (depth === 0) start = i; depth++; }
    else if (text[i] === '}') { depth--; if (depth === 0) { const head = text.slice(text.lastIndexOf('}', start) + 1, start).trim(); out.push({ head, body: text.slice(start + 1, i) }); } }
  }
  return out;
}

test('every v3 layout rule is inside a max-width query of 768 px or less (desktop and v2 tablets untouched)', () => {
  for (const { head, body } of topLevelBlocks(css)) {
    if (head.startsWith('@media')) {
      const max = head.match(/max-width:\s*(\d+)px/);
      assert.ok(max && Number(max[1]) <= 768, `media query must target <= 768 px: ${head}`);
      continue;
    }
    if (head.startsWith(':root')) { assert.ok(!/[^-]\b(display|width|height|margin|padding|position)\s*:/.test(body), `tokens only in ${head}`); continue; }
    assert.match(head, /^\.mv3-title,/, `only the hide-new-elements rule may sit outside a media query: ${head}`);
    assert.equal(body.trim(), 'display:none');
  }
  const phone = topLevelBlocks(css).filter(b => /max-width:\s*768px/.test(b.head)).map(b => b.body).join('\n');
  assert.match(phone, /--v3-bg|--m-bg:var\(--v3-bg\)/);
  assert.match(css, /:root\[data-theme="dark"\]\{[^}]*--v3-bg:#070D1A/);    // dark = the design
});

// ------------------------------- boot splash (index.html) -------------------------------
function bootSplash({ session = {}, local = {}, reduce = false, mountedBeforeScript = false } = {}) {
  const script = html.match(/<script id="fd-boot-script">([\s\S]*?)<\/script>/)[1];
  let now = 0; const timers = [];
  const classes = new Set(); let attached = true;
  const el = { classList: { add: c => classes.add(c), contains: c => classes.has(c) },
    get parentNode() { return attached ? { removeChild: () => { attached = false; } } : null; } };
  const listeners = {};
  const store = obj => ({ getItem: k => (k in obj ? obj[k] : null), setItem: (k, v) => { obj[k] = String(v); } });
  const window = {
    __fdMounted: mountedBeforeScript, sessionStorage: store(session), localStorage: store(local),
    matchMedia: q => ({ matches: reduce && /reduced-motion/.test(q) }),
    setTimeout: (fn, ms) => { timers.push({ at: now + ms, fn }); return timers.length; },
    addEventListener: (name, fn) => { (listeners[name] ||= []).push(fn); },
  };
  const document = { getElementById: id => (id === 'fd-splash' ? el : null) };
  vm.runInNewContext(script, { window, document });
  const advance = ms => { const end = now + ms; for (;;) { timers.sort((a, b) => a.at - b.at); const t = timers[0]; if (!t || t.at > end) break; timers.shift(); now = t.at; t.fn(); } now = end; };
  const mount = () => { window.__fdMounted = true; (listeners['findoc:mounted'] || []).forEach(f => f()); };
  return { advance, mount, classes, removed: () => !attached, session, window };
}

test('splash: plays once, stays while the app loads (dots), leaves after React mounts and is removed from the DOM', () => {
  const s = bootSplash();
  assert.equal(s.session['findoc.splash.seen'], '1');
  s.mount();                                  // React ready early: still wait for the 1.6 s animation
  s.advance(1500); assert.equal(s.removed(), false); assert.equal(s.classes.has('fd-out'), false);
  s.advance(100);  assert.equal(s.classes.has('fd-out'), true);   // 250 ms fade starts
  s.advance(250);  assert.equal(s.removed(), true);               // gone: no hidden overlay catching taps

  const slow = bootSplash();
  slow.advance(1600); assert.equal(slow.classes.has('fd-wait'), true); assert.equal(slow.removed(), false);  // logo + 3 dots
  slow.mount(); slow.advance(250); assert.equal(slow.removed(), true);
});

test('splash: hard cap 4 s even if the app never mounts; never waits on the network', () => {
  const s = bootSplash();
  s.advance(3999); assert.equal(s.removed(), false);
  s.advance(1 + 250); assert.equal(s.removed(), true);
  assert.doesNotMatch(html.match(/<script id="fd-boot-script">([\s\S]*?)<\/script>/)[1], /fetch\(|XMLHttpRequest/);
});

test('splash: skipped on a second load in the same session, and for a signed-in user opening a new tab', () => {
  const second = bootSplash({ session: { 'findoc.splash.seen': '1' } });
  assert.equal(second.removed(), true); assert.equal(second.window.__fdSplash.skipped, true);
  const signedIn = bootSplash({ local: { 'findoc.signedIn': '1' } });
  assert.equal(signedIn.removed(), true);
  assert.match(shell, /localStorage\.setItem\('findoc\.signedIn', '1'\)/);
  assert.match(login, /localStorage\.removeItem\('findoc\.signedIn'\)/);
});

test('splash: prefers-reduced-motion shows the static logo until React mounts, then leaves', () => {
  const s = bootSplash({ reduce: true });
  assert.equal(s.classes.has('fd-static'), true);
  s.advance(3000); assert.equal(s.removed(), false);
  s.mount(); s.advance(0); assert.equal(s.removed(), true);
  assert.match(html, /@media \(prefers-reduced-motion: reduce\)/);
});

test('splash markup: inline, accessible, #070D1A from the first paint, one pass (no looping logo)', () => {
  assert.match(html, /<div id="fd-splash" role="status" aria-label="Loading FinDoc">/);
  assert.match(html, /html,body\{background:#070D1A;margin:0\}/);
  assert.match(html, /\.fd-once\{animation-duration:1\.6s;animation-iteration-count:1;/);
  assert.ok(html.indexOf('id="fd-splash"') < html.indexOf('src="/src/main.jsx"'), 'splash paints before the bundle');
  assert.doesNotMatch(html, /<html[^>]*style=/, 'no inline style on <html> that would outrank the app CSS on desktop');
  assert.match(main, /dispatchEvent\(new Event\('findoc:mounted'\)\)/);
});

// ------------------------------- layout behaviour -------------------------------
test('sign-in scrolls on phones (body is overflow:hidden for the app) and Sign in is pinned above the safe area', () => {
  const phone = topLevelBlocks(css).filter(b => /max-width:\s*768px/.test(b.head)).map(b => b.body).join('\n');
  assert.match(phone, /\.login-d\{height:100dvh;min-height:0;overflow-y:auto/);
  assert.match(phone, /\.login-d \.ld-signin\{position:fixed;[^}]*bottom:calc\(44px \+ env\(safe-area-inset-bottom,0px\)\)/);
});

test('v3 header: logo + title + at most one icon + avatar; the other icons stay reachable (composer + menu, More)', () => {
  assert.match(chrome, /const PRIMARY = \{ assistant: 'history', board: 'history', portfolio: 'history', compare: 'history', markets: 'quick', dashboard: 'upload' \}/);
  const phone = topLevelBlocks(css).filter(b => /max-width:\s*768px/.test(b.head)).map(b => b.body).join('\n');
  assert.match(phone, /\.mv2-header-actions>\*:not\(\.mv3-primary\)\{display:none!important\}/);
  for (const action of ['Attach a report', 'New chat', 'Download this analysis (PDF)', 'What FinDoc remembers', 'Evidence for this chat']) assert.ok(shell.includes(action), action);
  assert.match(chrome, /label="Ask Fin about a page"/);
  assert.match(chrome, /className="mv3-avatar-btn"/);
});

test('one source card per answer: same file + page counted once, the rest behind "show all sources"', () => {
  const card = sourceCard({ citations: [
    { citation_id: 'S1', title: 'Kaveri_Lifesciences_FY2025_Results.pdf', page: 1 },
    { citation_id: 'S3', title: 'Kaveri_Lifesciences_FY2025_Results.pdf', page: 1 },
    { citation_id: 'S4', title: 'Kaveri_Lifesciences_FY2025_Results.pdf', page: 2 },
  ] });
  assert.deepEqual({ title: card.title, page: card.page, total: card.total, more: card.more }, { title: 'Kaveri_Lifesciences_FY2025_Results.pdf', page: 1, total: 2, more: 1 });
  assert.equal(sourceCard({ citations: [] }), null);
});

test('review queue: phones filter by status (Open first); desktop still lists every case', () => {
  assert.match(panels, /useState\(\(\)=>phone && items\.some\(r=>reviewStatus\(r\)==='open'\) \? 'open' : null\)/);
  assert.match(panels, /const shown = filter \? items\.filter\(r=>reviewStatus\(r\)===filter\) : items;/);
});
