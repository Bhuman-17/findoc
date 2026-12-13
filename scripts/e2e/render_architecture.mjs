// Render the architecture HTML sources to PNG (offline; no network, no secrets).
import { chromium } from 'playwright';
import { pathToFileURL } from 'node:url';
import path from 'node:path';
const dir = path.resolve(process.argv[2] || '../../docs/architecture');
const jobs = [['high_level_architecture.html', 'high_level_architecture.png', 2000], ['system_overview.html', 'system_overview.png', 2000]];
const browser = await chromium.launch({ channel: 'chrome' });
for (const [src, out, width] of jobs) {
  const page = await browser.newPage({ viewport: { width, height: 1000 }, deviceScaleFactor: 1.6 });
  await page.goto(pathToFileURL(path.join(dir, src)).href);
  await page.waitForTimeout(800);
  await page.screenshot({ path: path.join(dir, out), fullPage: true });
  await page.close();
  console.log('rendered', out);
}
await browser.close();
