// Sign in test accounts on the live site and save their API access tokens for the load test.
//   node scripts/e2e/get_tokens.mjs --url https://<app>.vercel.app --api https://findoc-api-vjie.onrender.com \
//        --email-var a=E2E_USER_A_EMAIL,b=E2E_USER_B_EMAIL,c=E2E_ADMIN_EMAIL \
//        --password-var a=E2E_USER_A_PASSWORD,b=E2E_USER_B_PASSWORD,c=E2E_ADMIN_PASSWORD [--channel chrome]
// Credentials are read from .env by NAME. Tokens are taken from the Authorization header of the app's
// own first API request and written ONLY to .findoc/loadtest_tokens (git-ignored). Nothing is printed
// except a count. Tokens expire (Auth0 default 24 h); rerun before each load test.
import { existsSync, mkdirSync, readFileSync, writeFileSync } from 'node:fs';
import { dirname, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

const ROOT = resolve(dirname(fileURLToPath(import.meta.url)), '../..');
const args = Object.fromEntries(process.argv.slice(2).reduce((acc, a, i, all) => (a.startsWith('--') ? [...acc, [a.slice(2), all[i + 1]]] : acc), []));
const pairs = v => Object.fromEntries(String(v || '').split(',').filter(Boolean).map(p => p.split('=').map(s => s.trim())));
const EMAIL = pairs(args['email-var']), PASSWORD = pairs(args['password-var']);
const env = (() => {
  const file = join(ROOT, '.env'); const out = {};
  if (existsSync(file)) for (const line of readFileSync(file, 'utf8').split(/\r?\n/)) {
    const m = line.match(/^\s*([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.*)\s*$/); if (m) out[m[1]] = m[2].replace(/^(['"])(.*)\1$/, '$2');
  }
  return { ...out, ...process.env };
})();
const secret = name => { if (!env[name]) throw new Error(`Missing ${name}`); return env[name]; };

async function token(browser, key) {
  const context = await browser.newContext();
  const page = await context.newPage();
  const api = new URL(args.api).host;
  let captured = null;
  page.on('request', req => {
    if (captured || new URL(req.url()).host !== api) return;
    const auth = req.headers().authorization || '';
    if (auth.startsWith('Bearer ') && auth.length > 40) captured = auth.slice(7);
  });
  await page.goto(args.url, { waitUntil: 'domcontentloaded' });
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
      await form.fill(secret(EMAIL[key]));
      await page.locator('input[name="password"], input[type="password"]').first().fill(secret(PASSWORD[key]));
      await page.locator('button[type="submit"][name="action"], button[type="submit"]').first().click();
      await page.waitForLoadState('domcontentloaded').catch(() => {});
    }
  }
  await app.first().waitFor({ timeout: 60000 });
  for (let i = 0; i < 60 && !captured; i += 1) await page.waitForTimeout(500);
  await context.close();
  return captured;
}

const { chromium } = await import('playwright');
const browser = await chromium.launch(args.channel ? { channel: args.channel } : {});
const tokens = [];
for (const key of Object.keys(EMAIL)) {
  const t = await token(browser, key).catch(() => null);
  if (t) tokens.push(t);
}
await browser.close();
mkdirSync(join(ROOT, '.findoc'), { recursive: true });
writeFileSync(join(ROOT, '.findoc', 'loadtest_tokens'), tokens.join('\n'), { mode: 0o600 });
console.log(`saved ${tokens.length} of ${Object.keys(EMAIL).length} tokens to .findoc/loadtest_tokens`);
