// Browser render check for the report dashboard visuals with synthetic metrics; no auth or provider calls.
//   node scripts/e2e/report_visuals_offline.mjs [outDir]
import { createRequire } from 'node:module';
import { resolve, dirname } from 'node:path';
import { fileURLToPath } from 'node:url';
import { mkdirSync, readFileSync } from 'node:fs';
import assert from 'node:assert/strict';
import { chromium } from 'playwright';
const root=resolve(dirname(fileURLToPath(import.meta.url)),'../..');
const out=resolve(process.argv[2]||resolve(root,'.findoc/visuals'));mkdirSync(out,{recursive:true});
const require=createRequire(resolve(root,'frontend/package.json'));
const { build }=require('esbuild');
const component=resolve(root,'frontend/src/features/v1/ReportVisuals.jsx');
const co={scope:'consolidated',segment:'company-level'},P1='quarter ended 30 June 2026',P0='Quarter ended 30th September 2025';
const metrics={a:[{metric:'Total Revenue',value:40e9,unit:'INR',page:1,period:P1,...co},{metric:'Revenue Growth',value:10,unit:'%',page:1,period:P1,...co},
 {metric:'EBITDA',value:6e9,unit:'INR',page:1,period:P1,...co},{metric:'Net Income',value:3e9,unit:'INR',page:1,period:P1,...co},
 ...[['Snacks',50,2],['Coffee',24,1],['Salt',7,1],['International',16,1]].map(([s,v,p])=>({metric:'Revenue Growth',value:v,unit:'%',page:p,period:P1,scope:'segment',segment:s})),
 {metric:'Number of Stores',value:498,unit:'count',page:3,period:P1,scope:'segment',segment:'Cafes'},{metric:'New Product Launches',value:14,unit:'count',page:2,period:P1,...co}],
 b:[{metric:'Total Revenue',value:36e9,unit:'INR',page:1,period:P0,...co},{metric:'EBITDA',value:5.5e9,unit:'INR',page:1,period:P0,...co},{metric:'Net Income',value:2.8e9,unit:'INR',page:1,period:P0,...co}],
 empty:[]};
const css=['frontend/src/app/styles/answer-r11.css','frontend/src/features/pages/pages.css','frontend/src/features/v1/v1.css'].map(f=>readFileSync(resolve(root,f),'utf8')).join('\n');
const result=await build({stdin:{contents:`import React from 'react';import {createRoot} from 'react-dom/client';import V from ${JSON.stringify(component)};
const docs=[{document_id:'a',company_name:'Northwind Foods Limited',display_name:'Northwind Foods Limited Q1 FY27 Results'},{document_id:'b',company_name:'Northwind Foods Limited',display_name:'Northwind Foods Limited Q2 FY26 Results'},{document_id:'empty',company_name:'Solo Ltd',display_name:'Solo Ltd Notes'}];
const r=createRoot(document.getElementById('root'));window.show=id=>r.render(React.createElement(V,{key:id,doc:docs.find(d=>d.document_id===id),siblings:docs,onOpenPage:p=>{window.opened=p;}}));show('a');`,
 resolveDir:resolve(root,'frontend'),loader:'jsx'},jsx:'automatic',bundle:true,write:false,format:'iife',define:{'process.env.NODE_ENV':'"production"'},
 plugins:[{name:'fixture-api',setup(b){b.onResolve({filter:/services\/api$/},()=>({path:'fixture',namespace:'fixture'}));b.onLoad({filter:/.*/,namespace:'fixture'},()=>({contents:`const m=${JSON.stringify(metrics)};export const getDocumentMetrics=async id=>m[id]||[];`}));}}]});
const browser=await chromium.launch({channel:'chrome'}).catch(()=>chromium.launch({channel:'msedge'}));
const results=[];
try{
 for(const [w,h,theme] of [[1440,900,'dark'],[390,844,'dark'],[1440,900,'light']]){
  const page=await browser.newPage({viewport:{width:w,height:h}});const errors=[];page.on('pageerror',e=>errors.push(String(e)));page.on('console',m=>m.type()==='error'&&errors.push(m.text()));
  await page.route('**/*',route=>route.abort());
  await page.setContent(`<html data-theme="${theme}"><head><style>${css}</style></head><body class="app-shell" style="background:var(--a-bg);margin:0"><div class="app-shell v1-page" id="root"></div></body></html>`);
  await page.addScriptTag({content:result.outputFiles[0].text});
  await page.getByText('Headline figures',{exact:false}).waitFor();
  await page.getByText('Trend across reports',{exact:false}).waitFor();
  await page.waitForTimeout(900);
  const text=await page.locator('body').innerText();
  assert(text.includes('EBITDA margin')&&text.includes('15%')&&text.includes('calculated from p.1'),'ratios');
  assert(text.includes('Last year (derived)'),'derived label');
  assert(text.includes('Snacks')&&text.includes('Number of Stores · Cafes'),'segments/other');
  assert.equal(await page.locator('svg.recharts-surface').count()>=3,true,'charts drawn');
  const overflow=await page.evaluate(()=>document.documentElement.scrollWidth>window.innerWidth+1);
  assert(!overflow,'no horizontal scroll');
  await page.screenshot({path:resolve(out,`visuals-${w}-${theme}.png`),fullPage:true});
  await page.evaluate(()=>window.show('empty'));await page.waitForTimeout(400);
  const empty=await page.locator('body').innerText();assert(empty.includes('Not enough figures for a chart.')&&!empty.includes('Trend across reports'),'empty state');
  assert.deepEqual(errors,[]);results.push({w,theme,ok:true});await page.close();
 }
 console.log('PASS report visuals offline',JSON.stringify(results));
}finally{await browser.close();}
