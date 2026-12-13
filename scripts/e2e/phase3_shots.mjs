// MASTER RUN 4, Phase 3 gate screenshots: each new document's dashboard and its gate answer in My reports > Ask,
// at 1440 px. Local sign-in mode. Run from a folder where `playwright` resolves:
//   node phase3_shots.mjs --url http://127.0.0.1:5191 --out <repo>/evaluation/ui/v1/phase3
import { mkdirSync, writeFileSync } from 'node:fs';
import { join, resolve } from 'node:path';

const argv = process.argv.slice(2);
const one = n => { const i = argv.indexOf(`--${n}`); return i >= 0 ? argv[i + 1] : undefined; };
const URL = one('url') || 'http://127.0.0.1:5191';
const OUT = resolve(one('out') || 'evaluation/ui/v1/phase3');
mkdirSync(OUT, { recursive: true });
const { chromium } = await import('playwright');
const browser = await chromium.launch({ channel: 'chrome' }).catch(() => chromium.launch({ channel: 'msedge' }));
const CASES = [
  ['a-results', 'Northwind Foods Limited', ['Rank the segments by revenue', 'What was EBITDA margin?', 'Give me a visual that explains growth']],
  ['b-policy', 'Northwind Investment Policy', ['List the limits from strictest to loosest']],
  ['c-chart-image', 'Northwind Foods Report FY27', ['What revenue values does the chart show for each quarter?']],
];
const results = [];
for (const [name, doc, questions] of CASES) {
  const ctx = await browser.newContext({ viewport: { width: 1440, height: 1000 }, deviceScaleFactor: 1 });
  const page = await ctx.newPage();
  const errors = [];
  page.on('pageerror', e => errors.push(String(e.message).slice(0, 160)));
  await page.goto(URL, { waitUntil: 'domcontentloaded' });
  await page.evaluate(() => localStorage.setItem('findoc.theme', 'dark')); await page.reload({ waitUntil: 'domcontentloaded' });
  await page.waitForTimeout(2500);
  await page.locator('aside nav.side-nav button', { hasText: 'My reports' }).first().click({ force: true });
  await page.waitForTimeout(2500);
  await page.getByText(doc, { exact: false }).first().click({ force: true }).catch(() => errors.push(`no doc ${doc}`));
  await page.waitForTimeout(7000);
  await page.screenshot({ path: join(OUT, `${name}-dashboard-1440.png`), fullPage: true });
  await page.getByRole('tab', { name: 'Ask' }).first().click({ force: true }).catch(() => errors.push('no Ask tab'));
  await page.waitForTimeout(1500);
  for (const [i, q] of questions.entries()) {
    const box = page.getByPlaceholder(/Ask about this report/i).first();
    await box.fill(q).catch(() => errors.push('no ask box'));
    await box.press('Enter').catch(() => {});
    await page.waitForTimeout(16000);
    await page.screenshot({ path: join(OUT, `${name}-ask${i + 1}-1440.png`), fullPage: true });
  }
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
  results.push({ name, doc, questions, errors, overflow_px: overflow });
  await ctx.close();
}
await browser.close();
writeFileSync(join(OUT, 'shots.json'), JSON.stringify(results, null, 1));
console.log(JSON.stringify(results, null, 1));
