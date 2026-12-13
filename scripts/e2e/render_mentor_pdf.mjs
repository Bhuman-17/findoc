// Render docs/14_Mentor_QA.md to docs/14_Mentor_QA.pdf (Chrome print; Mermaid diagrams drawn).
// The Markdown is read locally; only the pinned marked/mermaid libraries are fetched from the CDN.
import { chromium } from 'playwright';
import fs from 'node:fs'; import path from 'node:path'; import { pathToFileURL } from 'node:url';
const docs = path.resolve('../../docs');
const md = fs.readFileSync(path.join(docs, '14_Mentor_QA.md'), 'utf8').replace(/^<!--[\s\S]*?-->\s*/, '');
const html = `<!doctype html><html><head><meta charset="utf-8"><base href="${pathToFileURL(docs).href}/">
<style>body{font:11pt/1.5 "Segoe UI",Arial,sans-serif;color:#14213d;max-width:900px;margin:0 auto}h1{font-size:22pt;color:#0f766e}
h2{font-size:14pt;border-bottom:1px solid #d6dde8;padding-bottom:3px;margin-top:22px;break-after:avoid}code{background:#f1f4f9;padding:1px 4px;border-radius:3px;font-size:9.5pt}
pre{background:#f1f4f9;padding:8px;border-radius:6px;white-space:pre-wrap;font-size:9pt}table{border-collapse:collapse;width:100%;font-size:9pt;margin:8px 0}
td,th{border:1px solid #cbd5e1;padding:3px 6px;vertical-align:top}th{background:#eef2f7}img{max-width:100%}.mermaid{text-align:center;break-inside:avoid}a{color:#1d4ed8}</style>
<script src="https://cdn.jsdelivr.net/npm/marked@12.0.2/marked.min.js"></script>
<script src="https://cdn.jsdelivr.net/npm/mermaid@10.9.1/dist/mermaid.min.js"></script></head><body><div id="c"></div>
<script>const md=${JSON.stringify(md)};
const r=new marked.Renderer();const code=r.code.bind(r);
r.code=(c,l)=> l==='mermaid'?'<div class="mermaid">'+c.replace(/</g,'&lt;')+'</div>':code(c,l);
document.getElementById('c').innerHTML=marked.parse(md,{renderer:r});
mermaid.initialize({startOnLoad:false,theme:'neutral'});
mermaid.run({querySelector:'.mermaid'}).then(()=>{document.body.dataset.ready='1'}).catch(e=>{document.body.dataset.ready='err:'+e.message});</script></body></html>`;
const tmp = path.join(docs, '_mentor_print_tmp.html'); fs.writeFileSync(tmp, html);
const browser = await chromium.launch({ channel: 'chrome' });
const page = await browser.newPage();
try {
  await page.goto(pathToFileURL(tmp).href);
  await page.waitForFunction(() => document.body.dataset.ready, null, { timeout: 60000 });
  const state = await page.evaluate(() => document.body.dataset.ready);
  const counts = await page.evaluate(() => ({ diagrams: document.querySelectorAll('.mermaid svg').length, h2: document.querySelectorAll('h2').length, imgs: [...document.images].filter(i => i.naturalWidth > 0).length }));
  await page.pdf({ path: path.resolve('../../docs/14_Mentor_QA.pdf'), format: 'A4', printBackground: true,
    margin: { top: '16mm', bottom: '16mm', left: '14mm', right: '14mm' }, displayHeaderFooter: true,
    headerTemplate: '<span></span>', footerTemplate: '<div style="font-size:8px;width:100%;text-align:center;color:#64748b">FinDoc Mentor Q&amp;A · page <span class="pageNumber"></span> / <span class="totalPages"></span></div>' });
  console.log(state, JSON.stringify(counts));
} finally { await browser.close(); fs.unlinkSync(tmp); }
