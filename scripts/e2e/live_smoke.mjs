// MASTER RUN 3 final deploy, step 5: light live smoke. Signs in once as the test user (credentials read from .env
// by NAME, never printed), opens every page, asks one question, runs one Board run with a Portfolio check-up queued
// behind it, then 3 users x N minutes of chat + Markets through the API with the same session token (held in memory
// only, never printed or written). Writes results.json + screenshots.
//   node scripts/e2e/live_smoke.mjs --url https://findoc-sooty.vercel.app --api https://findoc-api-vjie.onrender.com \
//        --email-var E2E_USER_A_EMAIL --password-var E2E_USER_A_PASSWORD --out ../FinDoc-screens/live-smoke [--minutes 3]
import { existsSync, mkdirSync, readFileSync, writeFileSync } from 'node:fs';
import { dirname, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

const ROOT = resolve(dirname(fileURLToPath(import.meta.url)), '../..');
const argv = process.argv.slice(2);
const one = name => { const i = argv.indexOf(`--${name}`); return i >= 0 ? argv[i + 1] : undefined; };
const env = (() => {
  const file = join(ROOT, '.env'); const out = {};
  if (existsSync(file)) for (const line of readFileSync(file, 'utf8').split(/\r?\n/)) {
    const m = line.match(/^\s*([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.*)\s*$/); if (m) out[m[1]] = m[2].replace(/^(['"])(.*)\1$/, '$2');
  }
  return { ...out, ...process.env };
})();
const secret = name => { if (!env[name]) throw new Error(`Missing ${name}`); return env[name]; };
const API = (one('api') || '').replace(/\/$/, '');
const OUT = resolve(one('out') || join(ROOT, '..', 'FinDoc-screens', 'live-smoke'));
const MINUTES = Number(one('minutes') || 3);
// One sign-in = one per-user budget (chat + Markets share 20 a minute): pace the 3 simulated users to fit it.
const PACE_S = Number(one('pace') || 12);
const SKIP = (one('skip') || '').split(',');
mkdirSync(OUT, { recursive: true });

const { chromium } = await import('playwright');
const browser = await chromium.launch({ channel: 'chrome' }).catch(() => chromium.launch({ channel: 'msedge' }));
const context = await browser.newContext({ viewport: { width: 1440, height: 900 } });
const page = await context.newPage();
const errors = [];
page.on('pageerror', e => errors.push(String(e.message || e).slice(0, 200)));
let bearer = null;
page.on('request', r => { const h = r.headers().authorization; if (h && r.url().startsWith(API)) bearer = h; });

await page.goto(one('url'), { waitUntil: 'domcontentloaded' });
const login = page.getByRole('button', { name: /sign in/i }).locator('visible=true');
const app = page.getByRole('button', { name: 'Ask FinDoc' }).locator('visible=true');
await login.or(app).first().waitFor({ timeout: 60000 });
if (await login.isVisible().catch(() => false)) {
  await login.click();
  const form = page.locator('input[name="username"], input[type="email"]').locator('visible=true').first();
  const consent = page.getByRole('button', { name: /^accept$/i }).locator('visible=true');
  for (let step = 0; step < 4; step += 1) {
    await form.or(consent).or(app).first().waitFor({ timeout: 60000 });
    if (await app.first().isVisible().catch(() => false)) break;
    if (await consent.first().isVisible().catch(() => false)) { await consent.first().click(); continue; }
    await form.fill(secret(one('email-var')));
    await page.locator('input[name="password"], input[type="password"]').first().fill(secret(one('password-var')));
    await page.locator('button[type="submit"][name="action"], button[type="submit"]').first().click();
    await page.waitForLoadState('domcontentloaded').catch(() => {});
  }
}
await app.first().waitFor({ timeout: 90000 });

const results = [];
const nav = async label => { await page.locator('aside nav.side-nav button', { hasText: label }).first().click(); await page.waitForTimeout(800); };
async function run(id, fn) {
  const t0 = Date.now(); const before = errors.length; let pass = false, detail = '';
  try { ({ pass, detail } = await fn()); } catch (e) { detail = `error: ${String(e.message || e).slice(0, 200)}`; }
  await page.screenshot({ path: join(OUT, `${id}.png`) }).catch(() => {});
  const pe = errors.slice(before); if (pe.length) { pass = false; detail += ` | page errors: ${pe.join('; ')}`; }
  const row = { id, pass, seconds: Math.round((Date.now() - t0) / 100) / 10, detail };
  results.push(row); console.log(`${pass ? 'PASS' : 'FAIL'} ${id} ${row.seconds}s ${detail}`);
  writeFileSync(join(OUT, 'results.json'), JSON.stringify(results, null, 2));
}
const call = async (method, path, body) => {
  const t0 = Date.now();
  const r = await fetch(API + path, { method, headers: { authorization: bearer, 'content-type': 'application/json' }, body: body ? JSON.stringify(body) : undefined });
  let data = null; try { data = await r.json(); } catch { /* streamed or empty */ }
  return { status: r.status, data, s: (Date.now() - t0) / 1000 };
};

await run('signin', async () => ({ pass: true, detail: 'signed in as the test user (session in memory)' }));

// Every page opens with its own content and no page errors.
for (const [label, marker] of [['Markets today', /Top gainers|NIFTY 50/i], ['Compare companies', /Compare/i], ['Portfolio check-up', /portfolio/i],
                               ['Investment Board', /Board|invest/i], ['My reports', /report/i], ['Ask FinDoc', /What would you like to know|Ask/i]]) {
  await run(`page-${label.toLowerCase().replace(/\W+/g, '-')}`, async () => {
    await nav(label); await page.waitForTimeout(2500);
    const text = await page.locator('main').first().innerText().catch(() => '');
    return { pass: marker.test(text) && text.length > 80, detail: `${text.length} chars` };
  });
}

// One chat question through the UI.
await run('ask-usd-inr', async () => {
  await nav('Ask FinDoc');
  const count = await page.locator('.message-row.assistant').count();
  const box = page.locator('textarea').locator('visible=true').first();
  await box.fill('What is USD to INR today?'); await box.press('Enter');
  await page.waitForFunction(n => document.querySelectorAll('.message-row.assistant').length > n, count, { timeout: 120000 });
  await page.waitForTimeout(6000);
  const a = (await page.locator('.message-row.assistant').last().innerText()).replace(/\s+/g, ' ');
  return { pass: /₹\s?\d|INR/i.test(a) && /\d{2}\.\d/.test(a), detail: a.slice(0, 160) };
});

if (!bearer) { console.log('FAIL no API session captured; API checks skipped'); await browser.close(); process.exit(1); }

// One Board run with a Portfolio check-up queued behind it (heavy jobs run one at a time).
if (!SKIP.includes('queue')) await run('queued-board-and-portfolio', async () => {
  const q = '₹5 lakh for 3 years, balanced: Infosys, TCS';
  const it = (await call('POST', '/api/board/intent', { query: q, document_ids: [], scope_mode: 'AUTO' })).data || {};
  const runR = await call('POST', '/api/board/runs', { objective: q, source_mode: 'indian_market', market_preferences: it.market_preferences,
    document_ids: [], scope_mode: 'AUTO', risk_preference: it.risk_preference || 'balanced', holdings: [] });
  if (!runR.data?.run_id) return { pass: false, detail: `board start ${runR.status}` };
  await new Promise(r => setTimeout(r, 1500));
  const job = (await call('POST', '/api/portfolio/checkup', { holdings: [{ name: 'TCS', amount: 100000 }, { name: 'ITC', amount: 80000 }], risk: 'medium' })).data;
  let queued = '', board = '', pf = '', historyId = null; const t0 = Date.now();
  while (Date.now() - t0 < 420000) {
    const j = (await call('GET', `/api/pages/jobs/${job.job_id}`)).data || {}; const b = (await call('GET', `/api/board/runs/${runR.data.run_id}`)).data || {};
    if (j.status === 'queued' && j.queue?.text) queued = j.queue.text;
    board = b.status; pf = j.status; historyId = j.history_id || historyId;
    if (['completed', 'failed', 'stopped'].includes(pf) && !['queued', 'running'].includes(board)) break;
    await new Promise(r => setTimeout(r, 2000));
  }
  // The check-up was smoke data, not one of the demo portfolios: remove it from the test user's history.
  if (historyId) await call('DELETE', `/api/history/item/${historyId}`);
  return { pass: ['completed', 'limited', 'needs_review'].includes(board) && pf === 'completed' && !!queued,
           detail: `board ${board} · portfolio ${pf} · waited: "${queued}" · ${Math.round((Date.now() - t0) / 1000)} s · smoke history removed: ${!!historyId}` };
});

// 3 users x MINUTES of chat + Markets (one session; ~10 questions a minute in total, under the per-user limit).
await run('three-users-chat-markets', async () => {
  const qs = ['USD to INR', 'gold price today', 'Where is Nifty 50 now?', 'How does a SIP work?', 'What is Infosys trading at?'];
  const stats = { chat: [], markets: [], errors: {}, live: [] }; const until = Date.now() + MINUTES * 60000;
  const bump = k => { stats.errors[k] = (stats.errors[k] || 0) + 1; };
  const chatOnce = async () => {
    const t0 = Date.now();
    const r = await fetch(API + '/api/query/stream', { method: 'POST', headers: { authorization: bearer, 'content-type': 'application/json' },
      body: JSON.stringify({ message: qs[Math.floor(Math.random() * qs.length)], scope_mode: 'AUTO', route_override: 'AUTO' }) });
    if (r.status !== 200) return bump(`chat ${r.status}`);
    const text = await r.text(); if (!/"type":\s*"result"/.test(text)) return bump('chat no result');
    stats.chat.push((Date.now() - t0) / 1000);
  };
  const user = async () => { while (Date.now() < until) {
    try { await chatOnce(); } catch (e) { bump('chat ' + e.name); }
    try { const m = await call('GET', '/api/markets/today'); if (m.status === 200 && m.data?.cards) stats.markets.push(m.s); else bump(`markets ${m.status}`); } catch (e) { bump('markets ' + e.name); }
    await new Promise(r => setTimeout(r, PACE_S * 1000 * (1 + Math.random() * 0.5)));
  } };
  const live = async () => { while (Date.now() < until) {
    try { stats.live.push((await fetch(API + '/api/live')).status); } catch { stats.live.push(0); }
    await new Promise(r => setTimeout(r, 10000));
  } };
  await Promise.all([user(), user(), user(), live()]);
  const p = (v, q) => { const s = [...v].sort((a, b) => a - b); return s.length ? s[Math.min(s.length - 1, Math.round(q * (s.length - 1)))].toFixed(1) : '–'; };
  const liveFail = stats.live.filter(x => x !== 200).length; const errs = Object.values(stats.errors).reduce((a, b) => a + b, 0);
  return { pass: errs === 0 && liveFail === 0,
           detail: `chat ${stats.chat.length} ok p50 ${p(stats.chat, .5)} s p95 ${p(stats.chat, .95)} s · markets ${stats.markets.length} ok p95 ${p(stats.markets, .95)} s · errors ${JSON.stringify(stats.errors)} · /api/live ${stats.live.length - liveFail}/${stats.live.length}` };
});

await browser.close();
console.log(`${results.filter(r => r.pass).length}/${results.length} passed · ${OUT}`);
