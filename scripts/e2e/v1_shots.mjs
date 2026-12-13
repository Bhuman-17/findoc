// MASTER RUN 4, Phase 1 gate: every v1 tab at 1440 px and 390 px, saved to evaluation/ui/v1/, plus basic accessibility
// checks per screen (controls without an accessible name, keyboard focus reaching the history panel, focus outline).
// Local sign-in mode. The admin tabs need a backend started with LOCAL_USER_ROLE=Admin (--admin-url).
//   node scripts/e2e/v1_shots.mjs --url http://127.0.0.1:5191 --admin-url http://127.0.0.1:5192 --out evaluation/ui/v1
import { mkdirSync, writeFileSync } from 'node:fs';
import { join, resolve } from 'node:path';

const argv = process.argv.slice(2);
const one = n => { const i = argv.indexOf(`--${n}`); return i >= 0 ? argv[i + 1] : undefined; };
const URL = one('url') || 'http://127.0.0.1:5191';
const ADMIN = one('admin-url');
const OUT = resolve(one('out') || 'evaluation/ui/v1');
mkdirSync(OUT, { recursive: true });
const { chromium } = await import('playwright');
const browser = await chromium.launch({ channel: 'chrome' }).catch(() => chromium.launch({ channel: 'msedge' }));
const results = [];

const SCREENS = [
  ['V1Ask', 'Ask FinDoc', [{ click: '.v1h-open', wait: 3500 }]],
  ['V1Markets', 'Markets today', [{ wait: 12000 }]],
  ['V1Board', 'Investment Board', [{ click: '.v1h-open', wait: 5000 }]],
  ['V1Portfolio', 'Portfolio check-up', [{ click: '.v1h-open', wait: 4000 }]],
  ['V1Compare', 'Compare companies', [{ click: '.v1h-open', wait: 4000 }]],
  ['V1ReportsDashboard', 'My reports', [{ text: 'Infosys', wait: 9000 }]],
  ['V1ReportsRisks', 'My reports', [{ text: 'Infosys', wait: 6000 }, { tab: 'Risks', wait: 40000 }]],
  ['V1ReportsAsk', 'My reports', [{ text: 'Infosys', wait: 6000 }, { tab: 'Ask', wait: 2000 }]],
  ['V1ReportsPolicy', 'My reports', [{ text: 'Investment Strategy', wait: 6000 }]],
];
const ADMIN_SCREENS = [
  ['AdminOverview', 'Admin console', [{ wait: 2500 }]],
  ['AdminSLO', 'Admin console', [{ tab: 'SLO scorecard', wait: 2500 }]],
  ['AdminArchitecture', 'Admin console', [{ tab: 'Architecture', wait: 2500 }]],
  ['AdminUsage', 'Admin console', [{ tab: 'Users and usage', wait: 2000 }]],
];

async function a11y(page) {
  return page.evaluate(() => {
    const visible = el => { const r = el.getBoundingClientRect(); const s = getComputedStyle(el); return r.width > 0 && r.height > 0 && s.visibility !== 'hidden' && s.display !== 'none'; };
    const named = el => {
      if (el.getAttribute('aria-label') || el.getAttribute('aria-labelledby') || el.getAttribute('title')) return true;
      if (el.labels && el.labels.length) return true;
      if (['INPUT', 'TEXTAREA'].includes(el.tagName) && el.getAttribute('placeholder')) return true;   // weak, but announced
      return (el.innerText || el.value || '').trim().length > 0 || !!el.querySelector('img[alt]');
    };
    const ctrls = [...document.querySelectorAll('main button, main input:not([type=hidden]), main select, main textarea, main [role=button], main [role=tab], aside button')].filter(visible);
    const unnamed = ctrls.filter(el => !named(el)).map(el => (el.outerHTML || '').slice(0, 120));
    return { controls: ctrls.length, unnamed };
  });
}

async function shoot(base, [name, nav, acts], vname, vp, phone) {
  const ctx = await browser.newContext({ viewport: vp, isMobile: phone, hasTouch: phone, deviceScaleFactor: 1 });
  const page = await ctx.newPage();
  const errors = [];
  page.on('pageerror', e => errors.push(String(e.message).slice(0, 160)));
  await page.goto(base, { waitUntil: 'domcontentloaded' });
  await page.evaluate(() => localStorage.setItem('findoc.theme', 'dark')); await page.reload({ waitUntil: 'domcontentloaded' });
  await page.waitForTimeout(2500);
  if (phone) { const m = page.getByRole('button', { name: /^Menu$/ }).first(); if (await m.isVisible().catch(() => false)) await m.click(); await page.waitForTimeout(300); }
  await page.locator('aside nav.side-nav button', { hasText: nav }).first().click({ force: true });
  if (phone) await page.getByRole('button', { name: 'Close navigation' }).first().click({ force: true }).catch(() => {});
  await page.waitForTimeout(1500);
  for (const a of acts) {
    if (a.click) { if (phone && a.click === '.v1h-open') { await page.locator('.v1h-sheet-btn').first().click({ force: true }).catch(() => {}); await page.waitForTimeout(500); } await page.locator(a.click).first().click({ force: true }).catch(() => errors.push(`no ${a.click}`)); }
    if (a.text) await page.getByText(a.text, { exact: false }).first().click({ force: true }).catch(() => errors.push(`no text ${a.text}`));
    if (a.tab) await page.getByRole('tab', { name: a.tab }).first().click({ force: true }).catch(() => errors.push(`no tab ${a.tab}`));
    await page.waitForTimeout(a.wait || 800);
  }
  // Keyboard: tabbing must reach a control inside the page (not get stuck), and a focus outline must be drawn.
  await page.keyboard.press('Tab'); await page.keyboard.press('Tab');
  const focus = await page.evaluate(() => { const el = document.activeElement; const s = el ? getComputedStyle(el) : null;
    return { tag: el?.tagName, visibleOutline: !!s && (s.outlineStyle !== 'none' && parseFloat(s.outlineWidth) > 0 || s.boxShadow !== 'none') }; });
  const access = await a11y(page);
  await page.evaluate(() => { for (const el of [document.documentElement, document.body, document.querySelector('#root'), document.querySelector('.app-shell'), document.querySelector('main.workspace')]) if (el) { el.style.height = 'auto'; el.style.maxHeight = 'none'; el.style.overflow = 'visible'; } });
  await page.waitForTimeout(400);
  const h = await page.evaluate(() => Math.min(6000, Math.max(innerHeight, document.querySelector('main.workspace')?.scrollHeight || 0)));
  await page.setViewportSize({ width: vp.width, height: h }); await page.waitForTimeout(1600);   // in-view entrances finish
  const file = join(OUT, `${name}-${vname}.png`);
  await page.screenshot({ path: file });
  const overflow = await page.evaluate(() => Math.max(0, document.documentElement.scrollWidth - innerWidth));
  results.push({ screen: name, view: vname, file: `${name}-${vname}.png`, page_errors: errors, overflow_px: overflow, focus, controls: access.controls, unnamed_controls: access.unnamed });
  console.log(`${name}-${vname}: errors ${errors.length} · overflow ${overflow}px · unnamed ${access.unnamed.length}/${access.controls} · focus ${focus.tag} outline ${focus.visibleOutline}`);
  await ctx.close();
}

for (const [vname, vp, phone] of [['1440', { width: 1440, height: 900 }, false], ['390', { width: 390, height: 844 }, true]]) {
  for (const s of SCREENS) await shoot(URL, s, vname, vp, phone);
  if (ADMIN) for (const s of ADMIN_SCREENS) await shoot(ADMIN, s, vname, vp, phone);
}
await browser.close();
writeFileSync(join(OUT, 'results.json'), JSON.stringify(results, null, 2));
console.log(`saved ${results.length} screenshots to ${OUT}`);
