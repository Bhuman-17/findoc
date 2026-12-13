// MASTER RUN 3 task 8: demo history on the TEST account only. Signs in as the test user (credentials from .env by
// NAME, never printed; the session token is kept in memory only, never printed or written).
//   --mode inventory  read-only: what Portfolio, Compare and My reports hold now
//   --mode seed       one at a time: the 3 sample portfolios saved by name and the 3 demo comparisons; then removes the
//                     other Portfolio/Compare history items (test data from our own runs: history went live today)
//   node scripts/e2e/demo_history_live.mjs --url https://findoc-sooty.vercel.app --api https://findoc-api-vjie.onrender.com \
//        --email-var E2E_USER_A_EMAIL --password-var E2E_USER_A_PASSWORD --mode inventory
import { existsSync, readFileSync } from 'node:fs';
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
const MODE = one('mode') || 'inventory';

const { chromium } = await import('playwright');
const browser = await chromium.launch({ channel: 'chrome' }).catch(() => chromium.launch({ channel: 'msedge' }));
const page = await (await browser.newContext({ viewport: { width: 1440, height: 900 } })).newPage();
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
for (let i = 0; i < 20 && !bearer; i += 1) {
  if (i === 3) await page.locator('aside nav.side-nav button', { hasText: 'Portfolio check-up' }).first().click().catch(() => {});
  await page.waitForTimeout(1000);
}
await browser.close();
if (!bearer) { console.log('no API session captured'); process.exit(1); }

let resets = 0;
const call = async (method, path, body, tries = 3) => {
  let r;
  try {
    r = await fetch(API + path, { method, headers: { authorization: bearer, 'content-type': 'application/json' }, body: body ? JSON.stringify(body) : undefined });
  } catch (e) {           // a dropped connection (seen once in the live smoke): report it and retry reads
    resets += 1; console.log(`network error on ${method} ${path}: ${e.cause?.code || e.message} (retry ${4 - tries}/3)`);
    if (tries <= 1 || method !== 'GET') throw e;
    await new Promise(res => setTimeout(res, 3000)); return call(method, path, body, tries - 1);
  }
  return finish(r, method, path);
};
const finish = async (r, method, path) => {
  let data = null; try { data = await r.json(); } catch { /* empty */ }
  if (r.status >= 400) throw new Error(`${method} ${path} -> ${r.status} ${JSON.stringify(data).slice(0, 160)}`);
  return data;
};
const sleep = ms => new Promise(r => setTimeout(r, ms));
async function waitJob(id) {
  const t0 = Date.now();
  while (Date.now() - t0 < 600000) {
    const j = await call('GET', `/api/pages/jobs/${id}`);
    if (['completed', 'failed', 'stopped'].includes(j.status)) return j;
    await sleep(2500);
  }
  return { status: 'timeout' };
}
const PAIRS = [['TCS', 'Infosys', /tata consultancy|tcs/i, /infosys/i], ['HDFC Bank', 'ICICI Bank', /hdfc bank/i, /icici bank/i],
               ['Maruti Suzuki', 'Tata Motors', /maruti/i, /tata motors/i]];
async function inventory() {
  const pf = await call('GET', '/api/history/portfolio'); const cmp = await call('GET', '/api/history/compare'); const docs = await call('GET', '/api/documents');
  console.log(`Portfolio history ${pf.items.length}:`);
  for (const i of pf.items) console.log(`  ${i.named ? 'saved' : 'auto '} ${i.title} · score ${i.score} · ${i.created_at}`);
  console.log(`My portfolios: ${pf.portfolios.map(p => `${p.name} (${p.checkups})`).join('; ') || 'none'}`);
  console.log(`Compare history ${cmp.items.length}:`);
  for (const i of cmp.items) console.log(`  ${i.title} · ${i.created_at}`);
  const pol = docs.filter(d => d.kind === 'policy'); const rep = docs.filter(d => d.kind !== 'policy');
  console.log(`Documents: ${pol.length} policies, ${rep.length} reports`);
  for (const d of rep) console.log(`  report: ${d.display_name} · ${d.page_count} p · ${d.status} · deletable ${d.can_delete} · ${d.created_at}`);
  return { pf, cmp, docs };
}

const before = await inventory();
if (MODE === 'seed') {
  const samples = (await call('GET', '/api/portfolio/checkup/sample')).examples;
  const keep = new Set();
  for (const s of samples) {
    const have = before.pf.items.find(i => i.named && i.title === s.label);
    if (have) { keep.add(have.id); console.log(`portfolio "${s.label}": already saved`); continue; }
    const sample = await call('GET', `/api/portfolio/checkup/sample?name=${encodeURIComponent(s.name)}`);
    const job = await call('POST', '/api/portfolio/checkup', { holdings: sample.holdings, risk: sample.risk, name: s.label });
    const done = await waitJob(job.job_id); if (done.history_id) keep.add(done.history_id);
    console.log(`portfolio "${s.label}": ${done.status} · saved ${!!done.history_id}`);
  }
  for (const [a, b, ra, rb] of PAIRS) {
    const have = before.cmp.items.find(i => ra.test(i.title) && rb.test(i.title));
    if (have) { keep.add(have.id); console.log(`compare ${a} vs ${b}: already saved`); continue; }
    const job = await call('POST', '/api/compare/companies', { a: { name: a }, b: { name: b } });
    const done = await waitJob(job.job_id); if (done.history_id) keep.add(done.history_id);
    console.log(`compare ${a} vs ${b}: ${done.status} · saved ${!!done.history_id}`);
  }
  for (const i of [...before.pf.items, ...before.cmp.items]) {
    if (!keep.has(i.id)) { await call('DELETE', `/api/history/item/${i.id}`); console.log(`removed test history item: ${i.title}`); }
  }
  console.log('--- after ---');
  await inventory();
  console.log(`network errors during the run: ${resets}`);
}
