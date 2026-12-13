// Sign in the E2E accounts on a FinDoc site; save Playwright storageState + API tokens under .findoc/ (git-ignored).
//   node scripts/e2e/live_login.mjs [--url https://findoc-sooty.vercel.app] [--api https://findoc-api-vjie.onrender.com]
// Credentials are read from .env BY NAME (E2E_USER_A_*, E2E_USER_B_*, E2E_ADMIN_*). Only counts are printed.
import { existsSync, mkdirSync, readFileSync, writeFileSync } from 'node:fs';
import { dirname, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
const ROOT = resolve(dirname(fileURLToPath(import.meta.url)), '../..');
const argv = process.argv.slice(2);
const arg = (k, d) => { const i = argv.indexOf(`--${k}`); return i >= 0 ? argv[i + 1] : d; };
const URL_ = arg('url', 'https://findoc-sooty.vercel.app'), API = arg('api', 'https://findoc-api-vjie.onrender.com');
const env = (() => { const out = {}; const f = join(ROOT, '.env');
  if (existsSync(f)) for (const line of readFileSync(f, 'utf8').split(/\r?\n/)) {
    const m = line.match(/^\s*([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.*)\s*$/); if (m) out[m[1]] = m[2].replace(/^(['"])(.*)\1$/, '$2'); }
  return { ...out, ...process.env }; })();
const USERS = { a: 'E2E_USER_A', b: 'E2E_USER_B', admin: 'E2E_ADMIN' };
const OUT = join(ROOT, '.findoc', 'e2e'); mkdirSync(OUT, { recursive: true });
const { chromium } = await import('playwright');
const browser = await chromium.launch({ channel: 'chrome' }).catch(() => chromium.launch({ channel: 'msedge' }));
const tokens = {};
for (const [key, prefix] of Object.entries(USERS)) {
  if (!env[`${prefix}_EMAIL`]) { console.log(`${key}: missing ${prefix}_EMAIL`); continue; }
  const context = await browser.newContext();
  const page = await context.newPage();
  let captured = null; const apiHost = new URL(API).host;
  page.on('request', req => { if (captured || new URL(req.url()).host !== apiHost) return;
    const a = req.headers().authorization || ''; if (a.startsWith('Bearer ') && a.length > 40) captured = a.slice(7); });
  try {
    await page.goto(URL_, { waitUntil: 'domcontentloaded' });
    const login = page.getByRole('button', { name: /sign in/i }).locator('visible=true');
    const app = page.getByRole('button', { name: 'Ask FinDoc' }).locator('visible=true');
    await login.or(app).first().waitFor({ timeout: 60000 });
    if (await login.first().isVisible().catch(() => false)) {
      await login.first().click();
      const form = page.locator('input[name="username"], input[type="email"]').locator('visible=true').first();
      const consent = page.getByRole('button', { name: /^accept$/i }).locator('visible=true');
      for (let s = 0; s < 4; s++) {
        await form.or(consent).or(app).first().waitFor({ timeout: 60000 });
        if (await app.first().isVisible().catch(() => false)) break;
        if (await consent.first().isVisible().catch(() => false)) { await consent.first().click(); continue; }
        await form.fill(env[`${prefix}_EMAIL`]);
        await page.locator('input[name="password"], input[type="password"]').first().fill(env[`${prefix}_PASSWORD`]);
        await page.locator('button[type="submit"][name="action"], button[type="submit"]').first().click();
        await page.waitForLoadState('domcontentloaded').catch(() => {});
      }
    }
    await app.first().waitFor({ timeout: 60000 });
    for (let i = 0; i < 60 && !captured; i++) await page.waitForTimeout(500);
    await context.storageState({ path: join(OUT, `${key}.state.json`) });
    if (captured) tokens[key] = captured;
    console.log(`${key}: signed in, token ${captured ? 'captured' : 'NOT captured'}`);
  } catch (e) { console.log(`${key}: FAILED ${String(e.message).split('\n')[0].slice(0, 120)}`); }
  await context.close();
}
await browser.close();
writeFileSync(join(OUT, 'tokens.json'), JSON.stringify(tokens), { mode: 0o600 });
console.log(`saved ${Object.keys(tokens).length} tokens to .findoc/e2e/tokens.json`);
