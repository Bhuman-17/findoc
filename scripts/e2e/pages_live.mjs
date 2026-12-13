// MASTER RUN 2, step 9: live tests of Markets today, Compare companies, Portfolio check-up and Ask FinDoc with
// NEW examples. Signs in once (credentials read from .env by NAME, never printed), runs each case in the real
// UI, records pass/fail + seconds + a screenshot, and writes results.json next to the screenshots.
//   node scripts/e2e/pages_live.mjs --url https://findoc-sooty.vercel.app --out ../FinDoc-screens/step9 \
//        --email-var E2E_USER_A_EMAIL --password-var E2E_USER_A_PASSWORD [--only markets,compare,portfolio,ask]
//        [--theme dark] [--board-text "Rebalance this and add ₹2 lakh more."]
import { existsSync, mkdirSync, readFileSync, writeFileSync } from 'node:fs';
import { dirname, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { tmpdir } from 'node:os';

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
const OUT = resolve(one('out') || join(ROOT, '..', 'FinDoc-screens', 'step9'));
mkdirSync(OUT, { recursive: true });
const ONLY = (one('only') || 'markets,compare,portfolio,ask').split(',');
const THEME = one('theme') || 'dark';

const { chromium } = await import('playwright');
const browser = await chromium.launch({ channel: 'chrome' }).catch(() => chromium.launch({ channel: 'msedge' }));
const context = await browser.newContext({ viewport: { width: 1440, height: 900 } });
const page = await context.newPage();
const errors = [];
page.on('pageerror', e => errors.push(String(e.message || e).slice(0, 200)));
await page.goto(one('url'), { waitUntil: 'domcontentloaded' });
await page.evaluate(t => localStorage.setItem('findoc.theme', t), THEME).catch(() => {});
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
// The session lives in memory (Auth0 memory cache): no reload after sign-in. The theme was stored before sign-in;
// apply it in place as well.
await page.evaluate(t => { localStorage.setItem('findoc.theme', t); document.documentElement.setAttribute('data-theme', t); }, THEME);

const results = [];
const nav = async label => { await page.locator('aside nav.side-nav button', { hasText: label }).first().click(); await page.waitForTimeout(600); };
async function shot(name) {
  // The workspace scrolls inside its own panel: grow it so the full page fits one picture.
  await page.evaluate(() => { for (const el of [document.documentElement, document.body, document.querySelector('#root'), document.querySelector('.app-shell'), document.querySelector('main.workspace')]) if (el) { el.style.height = 'auto'; el.style.maxHeight = 'none'; el.style.overflow = 'visible'; } });
  const h = await page.evaluate(() => Math.min(6000, Math.max(900, document.querySelector('main.workspace')?.scrollHeight || 900)));
  await page.setViewportSize({ width: 1440, height: h });
  await page.waitForTimeout(400);
  const file = join(OUT, `${name}-${THEME}-desktop.png`);
  await page.screenshot({ path: file });
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.evaluate(() => { for (const el of [document.documentElement, document.body, document.querySelector('#root'), document.querySelector('.app-shell'), document.querySelector('main.workspace')]) if (el) { el.style.height = ''; el.style.maxHeight = ''; el.style.overflow = ''; } });
  return file;
}
async function run(id, title, fn) {
  const t0 = Date.now(); const before = errors.length;
  let pass = false, detail = '', file = null;
  try { ({ pass, detail } = await fn()); } catch (e) { detail = `error: ${String(e.message || e).slice(0, 200)}`; }
  try { file = await shot(id); } catch { /* keep the result */ }
  const pageErrors = errors.slice(before);
  if (pageErrors.length) { pass = false; detail += ` | page errors: ${pageErrors.join('; ')}`; }
  const row = { id, title, pass, seconds: Math.round((Date.now() - t0) / 100) / 10, detail, screenshot: file };
  results.push(row);
  console.log(`${pass ? 'PASS' : 'FAIL'} ${id} ${row.seconds}s ${detail}`);
  writeFileSync(join(OUT, 'results.json'), JSON.stringify(results, null, 2));
}
async function ask(q, { timeout = 120000 } = {}) {
  await nav('Ask FinDoc');
  const count = await page.locator('.message-row.assistant').count();
  const box = page.locator('textarea').locator('visible=true').first();
  await box.fill(q); await box.press('Enter');
  await page.waitForFunction(n => document.querySelectorAll('.message-row.assistant').length > n, count, { timeout });
  await page.waitForTimeout(1200);
  await page.locator('[aria-busy="true"], .typing, .status-line').first().waitFor({ state: 'detached', timeout }).catch(() => {});
  await page.waitForTimeout(2500);
  return (await page.locator('.message-row.assistant').last().innerText()).replace(/\s+/g, ' ');
}
const numbers = s => (String(s).match(/\d[\d,]*\.?\d*/g) || []).map(x => Number(x.replace(/,/g, '')));
async function jobDone(marker, timeout = 120000) {
  await page.getByText(marker).first().waitFor({ timeout });
  await page.waitForTimeout(800);
}

// -- Markets today ---------------------------------------------------------------------------------------------
if (ONLY.includes('markets')) {
  await run('markets-2-nifty-equals-chat', 'Ticker Nifty 50 = Ask FinDoc "Where is Nifty 50 now?"', async () => {
    await nav('Markets today');
    await page.getByText('Top gainers').first().waitFor({ timeout: 45000 });
    const card = await page.locator('.pg-kpi', { hasText: 'Nifty 50' }).first().locator('.pg-kpi-value').innerText();
    const pageValue = numbers(card)[0];
    const answer = await ask('Where is Nifty 50 now?');
    const chatValue = numbers(answer).find(v => v > 1000);
    return { pass: pageValue && chatValue && Math.abs(pageValue - chatValue) < 0.01, detail: `page ${pageValue} · chat ${chatValue}` };
  });
  await run('markets-3-filters', 'Global and Economy filters show only relevant, dated news', async () => {
    await nav('Markets today');
    await page.getByText('Top finance news').first().waitFor({ timeout: 45000 });
    await page.waitForFunction(() => document.querySelectorAll('.pg-news-item').length > 0, null, { timeout: 60000 }).catch(() => {});
    const out = [];
    for (const f of ['Global', 'Economy']) {
      await page.locator('.pg-news .pg-chip', { hasText: f }).first().click();
      await page.waitForTimeout(500);
      const rows = await page.locator('.pg-news-item').evaluateAll(els => els.map(e => ({ cat: e.querySelector('.pg-chip')?.textContent?.trim(), meta: e.querySelector('.pg-meta')?.textContent || '' })));
      const ok = rows.every(r => r.cat === f && /20\d\d-\d\d-\d\d|\d{1,2} \w{3}/.test(r.meta));
      out.push({ f, n: rows.length, ok });
    }
    return { pass: out.every(o => o.ok && o.n > 0), detail: out.map(o => `${o.f}: ${o.n} items${o.ok ? '' : ' (bad)'}`).join(' · ') };
  });
  await run('markets-1-nifty-chip', '"Why did Nifty move today?" example gives a dated answer', async () => {
    // Count answers on the chat page (Markets today does not show them), then click the example.
    await nav('Ask FinDoc');
    const count = await page.locator('.message-row.assistant').count();
    await nav('Markets today');
    await page.getByText('Ask about today').first().waitFor({ timeout: 45000 });
    const chip = page.locator('.pg-chip', { hasText: 'Why did Nifty move today?' }).first();
    const text = await chip.innerText();
    await chip.click();
    await page.waitForFunction(n => document.querySelectorAll('.message-row.assistant').length > n, count, { timeout: 120000 });
    await page.locator('[aria-busy="true"], .typing, .status-line').first().waitFor({ state: 'detached', timeout: 120000 }).catch(() => {});
    await page.waitForTimeout(3000);
    const answer = (await page.locator('.message-row.assistant').last().innerText()).replace(/\s+/g, ' ');
    const dated = /20\d\d|\b\d{1,2} (Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)|today/i.test(answer);
    return { pass: /nifty/i.test(answer) && dated && answer.length > 120, detail: `${text} → ${answer.slice(0, 140)}…` };
  });
}

// -- Compare companies ---------------------------------------------------------------------------------------------
async function compareNames(a, b) {
  await nav('Compare companies');
  for (const [slot, name] of [['a', a], ['b', b]]) {
    await page.locator(`fieldset.pg-slot >> nth=${slot === 'a' ? 0 : 1}`).getByRole('radio', { name: 'Company name' }).click();
    await page.locator(`#${slot}-name`).fill(name);
  }
  await page.locator('button.pg-btn.primary', { hasText: 'Compare' }).click();
  await jobDone('Send both to the Investment Board', 150000);
  const rows = await page.locator('.pg-face-row:not(.head)').count();
  const verdict = await page.locator('.pg-verdict-text').getAttribute('aria-label');
  const charts = await page.locator('.recharts-surface').count();
  const filled = await page.locator('.pg-face-row:not(.head) b').evaluateAll(bs => bs.filter(b => !/—/.test(b.textContent)).length);
  return { pass: rows === 8 && filled >= 12 && charts >= 4 && /leads on/.test(verdict || ''), detail: `${verdict} · ${filled}/16 numbers · ${charts} charts` };
}
if (ONLY.includes('compare')) {
  await run('compare-1-asian-vs-berger', 'Asian Paints vs Berger Paints (names only)', () => compareNames('Asian Paints', 'Berger Paints'));
  await run('compare-2-sun-vs-drreddy', "Sun Pharma vs Dr. Reddy's (names only)", () => compareNames('Sun Pharma', "Dr. Reddy's"));
}

if (ONLY.includes('whatchanged')) {
  // Two small official results PDFs of the same company (4 pages each), read through the PDF-link option.
  const links = [one('link-a'), one('link-b')];
  await run('compare-3-what-changed', 'What changed: two results PDFs of the same company (links)', async () => {
    await nav('Compare companies');
    for (const [i, slot] of ['a', 'b'].entries()) {
      await page.locator(`fieldset.pg-slot >> nth=${i}`).getByRole('radio', { name: 'PDF link' }).click();
      await page.locator('fieldset.pg-slot').nth(i).locator('input[type="url"]').fill(links[i]);
    }
    await page.locator('button.pg-btn.primary', { hasText: 'Compare' }).click();
    await page.getByText(/^What changed/).first().waitFor({ timeout: 600000 });
    await page.waitForFunction(() => !document.querySelector('.pg-working[aria-busy="true"]'), null, { timeout: 300000 });
    const tiles = await page.locator('.pg-card', { hasText: 'What changed' }).locator('.pg-kpi').count();
    const risks = await page.locator('.pg-card', { hasText: 'New or bigger risks' }).innerText();
    const tone = await page.locator('.pg-card', { hasText: 'Tone and guidance' }).innerText();
    return { pass: tiles >= 2, detail: `${tiles} change tiles · risks: ${risks.slice(19, 110)} · tone: ${tone.slice(18, 110)}` };
  });
}

// -- Portfolio check-up --------------------------------------------------------------------------------------------
async function checkup({ typed, file, risk, extra }) {
  await nav('Portfolio check-up');
  await page.locator('.pg-edit tbody tr').first().waitFor({ timeout: 20000 });
  for (let i = await page.locator('.pg-edit tbody tr').count(); i > 0; i -= 1) await page.getByRole('button', { name: /^Remove holding 1$/ }).click();
  if (typed) { await page.getByPlaceholder(/Reliance ₹3 lakh/).fill(typed); await page.getByRole('button', { name: 'Add', exact: true }).click(); }
  if (file) { await page.locator('input[type="file"][accept*=".csv"]').setInputFiles(file); await page.getByText(/^Read \d+ holdings/).waitFor({ timeout: 30000 }); }
  await page.getByRole('radio', { name: risk }).click();
  if (extra) await page.getByPlaceholder('e.g. 200000').fill(String(extra));
  await page.getByRole('button', { name: 'Check my portfolio' }).click();
  await jobDone('Ask the Investment Board for a rebalance plan', 150000);
  const score = await page.locator('.pg-health h2').innerText();
  const limit = await page.locator('.pg-card', { hasText: 'Policy check' }).locator('tbody tr').first().locator('td').nth(2).innerText();
  const rows = await page.locator('.pg-card', { hasText: 'Policy check' }).locator('tbody tr').count();
  const charts = await page.locator('.recharts-surface').count();
  return { score, limit, rows, charts };
}
if (ONLY.includes('portfolio')) {
  await run('portfolio-1-typed-medium', 'Typed holdings, medium risk', async () => {
    const r = await checkup({ typed: 'Reliance ₹3 lakh, Bajaj Finance ₹2 lakh, Asian Paints ₹1 lakh, SBI ₹1 lakh, Nippon India Small Cap Fund ₹1 lakh', risk: 'Medium', extra: 200000 });
    return { pass: /Health score \d+\/100/.test(r.score) && r.rows === 5 && r.limit === '10%' && r.charts >= 6, detail: `${r.score} · ${r.rows} policy rows at ${r.limit} · ${r.charts} charts` };
  });
  if (one('board-text')) {
    await run('portfolio-4-board-rebalance', 'Send test 1 to the Board: rebalance and add ₹2 lakh', async () => {
      await page.getByPlaceholder('e.g. 200000').fill('200000');
      await page.getByRole('button', { name: 'Ask the Investment Board for a rebalance plan' }).click();
      // The new run (objective starts "Rebalance my"), not whatever memo was open before.
      await nav('Investment Board');
      const item = page.locator('.board-history-open', { hasText: /^Rebalance my/ }).first();
      const started = await item.waitFor({ timeout: 90000 }).then(() => true).catch(() => false);
      if (!started) return { pass: false, detail: 'no Rebalance run appeared in Board history within 90 s' };
      await item.click();
      const done = await page.locator('.b2-answer').first().waitFor({ timeout: 300000 }).then(() => true).catch(() => false);
      const head = await page.locator('.b2-head, .board-run-head, h2').first().innerText().catch(() => '');
      const memo = done ? (await page.locator('.b2-answer').first().innerText()).replace(/\s+/g, ' ') : '';
      return { pass: done && memo.length > 80 && /reliance|bajaj|asian|state bank|sbi/i.test(memo), detail: `${head.slice(0, 80)} · ${memo.slice(0, 200) || 'memo did not appear in 5 min'}` };
    });
  }
  const csv = join(tmpdir(), 'zerodha-holdings-step9.csv');
  writeFileSync(csv, ['Instrument,Qty.,Avg. cost,LTP,Cur. val,P&L,Net chg.,Day chg.',
    'HDFCBANK,40,1500,1950,78000,18000,30.0,0.4', 'INFY,30,1400,1500,45000,3000,7.1,-0.2', 'ITC,150,400,420,63000,3000,5.0,0.1',
    'MARUTI,4,11000,12500,50000,6000,13.6,0.3', 'SUNPHARMA,30,1500,1750,52500,7500,16.7,0.2', 'LT,12,3300,3600,43200,3600,9.1,-0.1',
    'GOLDBEES,600,60,75,45000,9000,25.0,0.2', 'LIQUIDBEES,40,1000,1000,40000,0,0.0,0.0'].join('\n'));
  await run('portfolio-2-zerodha-high', 'Zerodha-style CSV, high risk, gold ETF + liquid fund (5% limit)', async () => {
    const r = await checkup({ file: csv, risk: 'High' });
    return { pass: /Health score \d+\/100/.test(r.score) && r.rows === 8 && r.limit === '5%', detail: `${r.score} · ${r.rows} policy rows at ${r.limit}` };
  });
  await run('portfolio-3-quantities-low', 'Quantities, low risk: Titan 20, L&T 15, HUL 30', async () => {
    const r = await checkup({ typed: 'Titan 20, L&T 15, Hindustan Unilever 30', risk: 'Low' });
    const priced = await page.locator('.pg-card', { hasText: 'By holding' }).innerText();
    return { pass: /Health score \d+\/100/.test(r.score) && r.rows === 3 && /Titan/.test(priced), detail: `${r.score} · ${r.rows} rows at ${r.limit}` };
  });
}

// -- Ask FinDoc --------------------------------------------------------------------------------------------------
if (ONLY.includes('ask')) {
  await run('ask-1-emi', 'EMI on ₹35 lakh at 8.6% for 25 years', async () => {
    const a = await ask('EMI on ₹35 lakh at 8.6% for 25 years?');
    return { pass: /28,4\d\d/.test(a), detail: a.slice(0, 200) };
  });
  await run('ask-2-kotak-axis', 'Compare Kotak Mahindra Bank and Axis Bank share prices', async () => {
    const a = await ask('Compare Kotak Mahindra Bank and Axis Bank share prices');
    const chart = await page.locator('.message-row.assistant').last().locator('.recharts-surface').count();
    return { pass: /kotak/i.test(a) && /axis/i.test(a) && /₹\s?\d/.test(a) && chart > 0, detail: `${chart} chart(s) · ${a.slice(0, 180)}` };
  });
  await run('ask-3-adani-results', 'Has Adani Ports announced results this quarter?', async () => {
    const a = await ask('Has Adani Ports announced results this quarter?');
    return { pass: /adani ports/i.test(a) && /(Q[1-4]|quarter|FY2?\d|20\d\d)/i.test(a) && a.length > 150, detail: a.slice(0, 200) };
  });
}

await browser.close();
const passed = results.filter(r => r.pass).length;
console.log(`${passed}/${results.length} passed · results.json and screenshots in ${OUT}`);
