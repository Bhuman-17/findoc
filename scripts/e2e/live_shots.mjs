// Screenshots of the live site for the go-live record (P7.2 / Step 9): signs in once as one test account,
// then for dark + light and desktop + phone opens the Investment Board memo of a named run (by objective text)
// and, optionally, asks chat questions. Credentials are read from .env by NAME and never printed.
//   node scripts/e2e/live_shots.mjs --url https://findoc-sooty.vercel.app --out ../FinDoc-screens/x \
//        --email-var E2E_USER_A_EMAIL --password-var E2E_USER_A_PASSWORD --run "TCS, Infosys, Wipro" [--ask "What is Infosys trading at?"]
import { existsSync, mkdirSync, readFileSync } from 'node:fs';
import { dirname, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

const ROOT = resolve(dirname(fileURLToPath(import.meta.url)), '../..');
const argv = process.argv.slice(2);
const multi = name => argv.flatMap((a, i) => (a === `--${name}` ? [argv[i + 1]] : []));
const one = name => multi(name)[0];
const env = (() => {
  const file = join(ROOT, '.env'); const out = {};
  if (existsSync(file)) for (const line of readFileSync(file, 'utf8').split(/\r?\n/)) {
    const m = line.match(/^\s*([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.*)\s*$/); if (m) out[m[1]] = m[2].replace(/^(['"])(.*)\1$/, '$2');
  }
  return { ...out, ...process.env };
})();
const secret = name => { if (!env[name]) throw new Error(`Missing ${name}`); return env[name]; };
const out = resolve(one('out') || join(ROOT, '..', 'FinDoc-screens', 'live'));
mkdirSync(out, { recursive: true });

const { chromium } = await import('playwright');
const browser = await chromium.launch({ channel: 'chrome' }).catch(() => chromium.launch({ channel: 'msedge' }));
const context = await browser.newContext({ viewport: { width: 1440, height: 900 } });
const page = await context.newPage();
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
const shots = [];
const VIEWS = [['desktop', { width: 1440, height: 900 }], ['phone', { width: 390, height: 844 }]];
for (const theme of (one('themes') || 'dark,light').split(',')) {
  for (const [vname, vp] of VIEWS) {
    await page.setViewportSize(vp);
    await page.evaluate(t => localStorage.setItem('findoc.theme', t), theme);
    await page.reload({ waitUntil: 'domcontentloaded' });
    await app.first().waitFor({ timeout: 60000 }).catch(() => {});
    for (const run of multi('run')) {
      const nav = page.getByRole('button', { name: 'Investment Board' }).locator('visible=true');
      if (!(await nav.count())) await page.getByRole('button', { name: /menu|navigation/i }).first().click().catch(() => {});
      await page.getByRole('button', { name: 'Investment Board' }).first().click();
      const item = page.locator('.board-history-open', { hasText: run }).first();
      await item.waitFor({ timeout: 30000 });
      await item.click();
      await page.locator('.b2-answer, .b2-card').first().waitFor({ timeout: 60000 });
      await page.waitForTimeout(2500);
      const file = join(out, `board-${run.replace(/[^A-Za-z0-9]+/g, '_').slice(0, 30)}-${theme}-${vname}.png`);
      await page.screenshot({ path: file, fullPage: true });
      shots.push(file);
    }
    for (const q of multi('ask')) {
      await page.getByRole('button', { name: 'Ask FinDoc' }).first().click();
      const box = page.locator('textarea').locator('visible=true').first();
      await box.fill(q); await box.press('Enter');
      await page.waitForTimeout(1500);
      await page.locator('[aria-busy="true"], .typing, .status-line').first().waitFor({ state: 'detached', timeout: 90000 }).catch(() => {});
      await page.waitForTimeout(4000);
      const file = join(out, `chat-${q.replace(/[^A-Za-z0-9]+/g, '_').slice(0, 30)}-${theme}-${vname}.png`);
      await page.screenshot({ path: file, fullPage: false });
      shots.push(file);
    }
  }
}
await browser.close();
console.log(`saved ${shots.length} screenshots to ${out}`);
