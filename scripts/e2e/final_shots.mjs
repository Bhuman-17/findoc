// MASTER RUN 3, task 5: screenshots of every page in dark/light x desktop/phone (local app, local sign-in mode).
// Opens stored results from history so each page shows real content, then saves full-page pictures.
//   node scripts/e2e/final_shots.mjs --url http://127.0.0.1:5190 --out ../FinDoc-screens/final
import { mkdirSync, writeFileSync } from 'node:fs';
import { resolve, join, dirname } from 'node:path';
import { fileURLToPath } from 'node:url';

const ROOT = resolve(dirname(fileURLToPath(import.meta.url)), '../..');
const argv = process.argv.slice(2);
const one = n => { const i = argv.indexOf(`--${n}`); return i >= 0 ? argv[i + 1] : undefined; };
const URL = one('url') || 'http://127.0.0.1:5190';
const OUT = resolve(one('out') || join(ROOT, '..', 'FinDoc-screens', 'final'));
mkdirSync(OUT, { recursive: true });
const { chromium } = await import('playwright');
const browser = await chromium.launch({ channel: 'chrome' }).catch(() => chromium.launch({ channel: 'msedge' }));
const VIEWS = [['desktop', { width: 1440, height: 900 }, false], ['phone', { width: 390, height: 844 }, true]];
const log = [];
const errors = [];

async function navTo(page, label, phone) {
  if (phone) {                                                   // the phone layout hides the sidebar behind a button
    const open = page.getByRole('button', { name: /History & reports|^Menu$/ }).first();
    if (await open.isVisible().catch(() => false)) await open.click();
    await page.waitForTimeout(300);
  }
  await page.locator('aside nav.side-nav button', { hasText: label }).first().click({ force: true });
  if (phone) await page.getByRole('button', { name: 'Close navigation' }).first().click({ force: true }).catch(() => {});
  await page.waitForTimeout(900);
}

async function full(page, name, theme, vname, vp) {
  await page.evaluate(() => { for (const el of [document.documentElement, document.body, document.querySelector('#root'), document.querySelector('.app-shell'), document.querySelector('main.workspace')]) if (el) { el.style.height = 'auto'; el.style.maxHeight = 'none'; el.style.overflow = 'visible'; } });
  const h = await page.evaluate(() => Math.min(7000, Math.max(800, document.querySelector('main.workspace')?.scrollHeight || 800)));
  await page.setViewportSize({ width: vp.width, height: h });
  await page.waitForTimeout(500);
  const file = join(OUT, `${name}-${theme}-${vname}.png`);
  await page.screenshot({ path: file });
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
  await page.setViewportSize(vp);
  await page.evaluate(() => { for (const el of [document.documentElement, document.body, document.querySelector('#root'), document.querySelector('.app-shell'), document.querySelector('main.workspace')]) if (el) { el.style.height = ''; el.style.maxHeight = ''; el.style.overflow = ''; } });
  log.push({ name, theme, view: vname, file, horizontal_overflow_px: Math.max(0, overflow) });
}

for (const theme of ['dark', 'light']) {
  for (const [vname, vp, phone] of VIEWS) {
    const context = await browser.newContext({ viewport: vp, isMobile: phone, hasTouch: phone, deviceScaleFactor: 1 });
    const page = await context.newPage();
    page.on('pageerror', e => errors.push(`${theme}/${vname}: ${String(e.message).slice(0, 160)}`));
    await page.goto(URL, { waitUntil: 'domcontentloaded' });
    await page.evaluate(t => localStorage.setItem('findoc.theme', t), theme);
    await page.reload({ waitUntil: 'domcontentloaded' });
    await page.waitForTimeout(2500);

    await navTo(page, 'Markets today', phone);
    await page.getByText('Top gainers').first().waitFor({ timeout: 45000 }).catch(() => {});
    await page.waitForTimeout(1500);
    await full(page, '3-markets-today', theme, vname, vp);

    await navTo(page, 'Investment Board', phone);
    const run = page.locator('.board-history-open', { hasText: "I've uploaded this report" }).first();
    if (await run.count()) { await run.click({ force: true }); await page.locator('.b2-answer').first().waitFor({ timeout: 30000 }).catch(() => {}); await page.waitForTimeout(1500); }
    await full(page, '5-investment-board-memo', theme, vname, vp);

    await navTo(page, 'Portfolio check-up', phone);
    const pf = page.locator('.pg-history-open').first();
    if (await pf.count()) { await pf.click({ force: true }); await page.locator('.pg-health').first().waitFor({ timeout: 20000 }).catch(() => {}); await page.waitForTimeout(1500); }
    await full(page, '6-portfolio-check-up', theme, vname, vp);

    await navTo(page, 'Compare companies', phone);
    const cmp = page.locator('.pg-history-open', { hasText: 'Tata Consultancy Services vs Infosys' }).first();
    if (await cmp.count()) { await cmp.click({ force: true }); await page.locator('.pg-verdict-text').first().waitFor({ timeout: 20000 }).catch(() => {}); await page.waitForTimeout(1500); }
    await full(page, '7-compare-companies', theme, vname, vp);

    await navTo(page, 'My reports', phone);
    const doc = page.locator('.document-row', { hasText: 'Infosys' }).first();
    if (await doc.count()) { await doc.click({ force: true }); await page.waitForTimeout(2500); }
    await full(page, '8-my-reports', theme, vname, vp);

    await navTo(page, 'Ask FinDoc', phone);
    const conv = page.locator('.conversation').first();
    if (await conv.count()) { await conv.click({ force: true }).catch(() => {}); await page.waitForTimeout(2500); }
    await full(page, '1-ask-findoc', theme, vname, vp);
    await context.close();
  }
}
await browser.close();
writeFileSync(join(OUT, 'shots.json'), JSON.stringify({ shots: log, page_errors: errors }, null, 2));
console.log(`saved ${log.length} screenshots to ${OUT}; page errors: ${errors.length}; pages with sideways overflow: ${log.filter(l => l.horizontal_overflow_px > 0).map(l => `${l.name}/${l.theme}/${l.view}`).join(', ') || 'none'}`);
