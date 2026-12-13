// v1.1 M-01 live E2E: in-chat memory survives logout -> login (fresh browser context = another device) -> reopen the
// same chat from History -> follow-ups. PAID: a few chat answers (~USD 0.01).
//   node scripts/e2e/memory_logout_live.mjs [--url https://findoc-sooty.vercel.app] [--chain sip|tata|both]
// Credentials are read from .env BY NAME (E2E_USER_A_EMAIL / E2E_USER_A_PASSWORD); nothing secret is printed.
// Writes .findoc/e2e/memory_logout_<chain>.json and screenshots (git-ignored).
import { existsSync, readFileSync, writeFileSync } from 'node:fs';
import { dirname, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
const ROOT = resolve(dirname(fileURLToPath(import.meta.url)), '../..');
const argv = process.argv.slice(2);
const arg = (k, d) => { const i = argv.indexOf(`--${k}`); return i >= 0 ? argv[i + 1] : d; };
const URL_ = arg('url', 'https://findoc-sooty.vercel.app');
const CHAIN = arg('chain', 'both');
const env = (() => { const out = {}; const f = join(ROOT, '.env');
  if (existsSync(f)) for (const line of readFileSync(f, 'utf8').split(/\r?\n/)) {
    const m = line.match(/^\s*([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.*)\s*$/); if (m) out[m[1]] = m[2].replace(/^(['"])(.*)\1$/, '$2'); }
  return { ...out, ...process.env }; })();
const OUT = join(ROOT, '.findoc', 'e2e');
const { chromium } = await import('playwright');

async function signIn(browser) {
  const context = await browser.newContext({ viewport: { width: 1440, height: 900 } });
  const page = await context.newPage();
  await page.goto(URL_, { waitUntil: 'domcontentloaded' });
  const login = page.getByRole('button', { name: /sign in/i }).locator('visible=true');
  const app = page.getByRole('button', { name: 'Ask FinDoc' }).locator('visible=true');
  await login.or(app).first().waitFor({ timeout: 90000 });
  if (await login.first().isVisible().catch(() => false)) {
    await login.first().click();
    const form = page.locator('input[name="username"], input[type="email"]').locator('visible=true').first();
    const consent = page.getByRole('button', { name: /^accept$/i }).locator('visible=true');
    for (let s = 0; s < 4; s++) {
      await form.or(consent).or(app).first().waitFor({ timeout: 90000 });
      if (await app.first().isVisible().catch(() => false)) break;
      if (await consent.first().isVisible().catch(() => false)) { await consent.first().click(); continue; }
      await form.fill(env.E2E_USER_A_EMAIL);
      await page.locator('input[name="password"], input[type="password"]').first().fill(env.E2E_USER_A_PASSWORD);
      await page.locator('button[type="submit"][name="action"], button[type="submit"]').first().click();
      await page.waitForLoadState('domcontentloaded').catch(() => {});
    }
  }
  await app.first().waitFor({ timeout: 90000 });
  return { context, page };
}

async function ask(page, text) {
  const before = await page.locator('.message-row.assistant').count();
  const box = page.getByLabel('Message FinDoc');
  await box.fill(text);
  await box.press('Enter');
  await page.waitForFunction(n => {
    const rows = [...document.querySelectorAll('.message-row.assistant')];
    return rows.length > n && !rows[rows.length - 1].querySelector('.is-draft');
  }, before, { timeout: 180000 });
  await page.waitForTimeout(800);
  const last = page.locator('.message-row.assistant').last();
  return (await last.locator('.message-bubble').innerText()).trim();
}

async function signOut(page) {
  await page.getByRole('button', { name: 'Account menu' }).first().click();
  await page.getByRole('menuitem', { name: /sign out/i }).click();
  await page.waitForLoadState('domcontentloaded').catch(() => {});
  await page.getByRole('button', { name: /sign in/i }).first().waitFor({ timeout: 60000 }).catch(() => {});
}

async function reopen(page, title) {
  await page.getByRole('button', { name: 'Ask FinDoc' }).first().click().catch(() => {});
  const item = page.getByRole('button', { name: new RegExp(title.replace(/[?.*+()]/g, m => '\\' + m), 'i') }).first();
  const fallback = page.locator('.v1h-panel, .chat-history, aside').getByText(title, { exact: false }).first();
  await item.or(fallback).first().waitFor({ timeout: 60000 });
  await (await item.isVisible().catch(() => false) ? item : fallback).click();
  await page.waitForTimeout(2500);
}

const CHAINS = {
  sip: { first: 'What is SIP?', title: 'What is SIP', follow: ['please elaborate', 'give an example with ₹5,000', 'yes'],
         check: a => /\bSIP\b|systematic investment|mutual fund|monthly/i.test(a) && !/outside FinDoc/i.test(a) },
  tata: { first: 'In my Tata Consumer Q1 FY27 report, who is the CEO?', title: 'Tata Consumer Q1 FY27', follow: ['and how many Starbucks stores?'],
          check: a => /498|starbucks|Sunil|D.Souza/i.test(a) },
};

const browser = await chromium.launch({ channel: 'chrome' }).catch(() => chromium.launch({ channel: 'msedge' }));
const results = {};
for (const name of (CHAIN === 'both' ? ['sip', 'tata'] : [CHAIN])) {
  const c = CHAINS[name]; const rows = [];
  try {
    let { context, page } = await signIn(browser);
    await page.getByRole('button', { name: 'Ask FinDoc' }).first().click().catch(() => {});
    const a0 = await ask(page, c.first); rows.push({ step: 'first', q: c.first, ok: c.check(a0), a: a0.slice(0, 400) });
    await signOut(page); rows.push({ step: 'signed_out', ok: true });
    await context.close();
    ({ context, page } = await signIn(browser)); rows.push({ step: 'signed_in_fresh_context', ok: true });
    await reopen(page, c.title); rows.push({ step: 'reopened_from_history', ok: true });
    for (const q of c.follow) { const a = await ask(page, q); rows.push({ step: 'follow', q, ok: c.check(a), a: a.slice(0, 400) }); }
    await page.screenshot({ path: join(OUT, `memory_logout_${name}.png`), fullPage: false });
    await context.close();
  } catch (e) { rows.push({ step: 'error', ok: false, a: String(e.message).split('\n')[0].slice(0, 200) }); }
  results[name] = { pass: rows.every(r => r.ok), rows };
  console.log(`${name}: ${results[name].pass ? 'PASS' : 'FAIL'}`); for (const r of rows) console.log(`  ${r.ok ? 'ok ' : 'BAD'} ${r.step} ${r.q || ''} :: ${(r.a || '').replace(/\s+/g, ' ').slice(0, 160)}`);
}
await browser.close();
writeFileSync(join(OUT, `memory_logout_${CHAIN}.json`), JSON.stringify(results, null, 1));
