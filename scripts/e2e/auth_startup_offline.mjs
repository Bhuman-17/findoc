// Real React effect ordering and protected child reads; every HTTP response is synthetic.
import {createRequire} from 'node:module';
import {resolve,dirname} from 'node:path';
import {fileURLToPath} from 'node:url';
import {writeFileSync} from 'node:fs';
import assert from 'node:assert/strict';
import {chromium} from 'playwright';

const root=resolve(dirname(fileURLToPath(import.meta.url)),'../..');
const require=createRequire(resolve(root,'frontend/package.json'));
const {build}=require('esbuild'),origin='https://auth.startup.fixture.test';
const source=`import React,{useState} from 'react';import{createRoot}from'react-dom/client';
import useApiAuth from ${JSON.stringify(resolve(root,'frontend/src/app/useApiAuth.js'))};
import Panel from ${JSON.stringify(resolve(root,'frontend/src/features/chat/UserMemoryPanel.jsx'))};
function Parent(){const[owner,setOwner]=useState('A');useApiAuth({isAuthenticated:true,getAccessTokenSilently:async()=> 'fixture-'+owner});return <><button onClick={()=>setOwner('B')}>Switch owner</button><Panel key={owner}/></>;}
createRoot(document.getElementById('root')).render(<Parent/>);`;
const built=await build({stdin:{contents:source,resolveDir:resolve(root,'frontend'),loader:'jsx'},bundle:true,write:false,format:'iife',jsx:'automatic',define:{'process.env.NODE_ENV':'"production"','import.meta.env.VITE_API_BASE_URL':JSON.stringify(origin),'import.meta.env.DEV':'false'}});
const browser=await chromium.launch({channel:'chrome'});
const context=await browser.newContext(),page=await context.newPage();
let reads=0,unauthorized=0,external=0,errors=0;
page.on('pageerror',()=>errors++);
page.on('console',message=>{if(message.type()==='error')errors++;});
try{
  await context.route('**/*',async route=>{
    const request=route.request(),url=new URL(request.url());
    if(url.origin!==origin){external++;return route.abort();}
    if(url.pathname==='/app.js')return route.fulfill({contentType:'application/javascript',body:built.outputFiles[0].text});
    if(url.pathname==='/api/me/memory'){
      reads++;
      const expected=reads===1?'Bearer fixture-A':'Bearer fixture-B';
      if(request.headers().authorization!==expected){unauthorized++;return route.fulfill({status:401,json:{detail:'Fixture authentication required'}});}
      return route.fulfill({json:{available:false,items:[]}});
    }
    return route.fulfill({contentType:'text/html',body:'<div id="root"></div><script src="/app.js"></script>'});
  });
  await page.goto(origin);
  await page.getByText('Memory is unavailable.',{exact:false}).waitFor({state:'attached',timeout:5000});
  await page.getByRole('button',{name:'Switch owner'}).click();
  await page.getByText('Memory is unavailable.',{exact:false}).waitFor({state:'attached',timeout:5000});
  assert.equal(reads,2);assert.equal(unauthorized,0);assert.equal(external,0);assert.equal(errors,0);
  const result={pass:true,first_protected_child_read_authenticated:true,owner_switch_uses_new_token:true,reads,unauthorized,external,console_or_page_errors:errors,paid_calls:0};
  writeFileSync(resolve(root,'../FinDoc-eval-runs/v101-20261119/auth-startup-offline.json'),JSON.stringify(result,null,2));
  console.log(JSON.stringify(result));
}catch(error){
  console.log(JSON.stringify({pass:false,error_class:error.constructor.name,reads,unauthorized,external,errors}));
  process.exitCode=1;
}finally{await browser.close();}
