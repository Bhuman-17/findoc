// Actual Auth0 SDK cache hydration and recovery boundary; all HTTP responses are synthetic.
import {createRequire} from 'node:module';import {resolve,dirname} from 'node:path';import {fileURLToPath} from 'node:url';
import {writeFileSync,mkdirSync} from 'node:fs';import assert from 'node:assert/strict';import {chromium,devices} from 'playwright';
const root=resolve(dirname(fileURLToPath(import.meta.url)),'../..'),require=createRequire(resolve(root,'frontend/package.json'));
const {build}=require('esbuild');
const source=`import React,{useEffect,useState} from 'react';import {createRoot} from 'react-dom/client';import {Auth0Provider,useAuth0} from '@auth0/auth0-react';import Boundary from ${JSON.stringify(resolve(root,'frontend/src/app/AuthSessionBoundary.jsx'))};import {AUTH_SESSION_OPTIONS} from ${JSON.stringify(resolve(root,'frontend/src/app/authSession.mjs'))};
function Probe(){const auth=useAuth0(),[profile,setProfile]=useState(null);useEffect(()=>{if(auth.isAuthenticated)auth.getAccessTokenSilently().then(token=>fetch('/api/me',{headers:{authorization:'Bearer '+token}})).then(r=>r.json()).then(setProfile);},[auth.isAuthenticated]);return <Boundary auth={auth}><main>{auth.isLoading?'Opening FinDoc':auth.isAuthenticated&&profile?<h1>Signed in {profile.name}</h1>:<h1>Sign in</h1>}</main></Boundary>;}
const stalled=new URLSearchParams(location.search).has('stalled');createRoot(document.getElementById('root')).render(stalled?<Boundary auth={{isLoading:true,loginWithRedirect:async()=>{}}}><p>Opening FinDoc</p></Boundary>:<Auth0Provider domain="auth.fixture.test" clientId="fixture-client" authorizationParams={{redirect_uri:location.origin,audience:'fixture-api'}} {...AUTH_SESSION_OPTIONS}><Probe/></Auth0Provider>);`;
const built=await build({stdin:{contents:source,resolveDir:resolve(root,'frontend'),loader:'jsx'},bundle:true,write:false,format:'iife',jsx:'automatic',define:{'process.env.NODE_ENV':'"production"'}});
const bundle=built.outputFiles[0].text,origin='https://findoc.fixture.test';
const browser=await chromium.launch({channel:'chrome',args:['--disable-third-party-cookies','--test-third-party-cookie-phaseout']});
const rows=[];
try{
 for(const label of ['iPhone 13','Pixel 7']){
  const {defaultBrowserType,...device}=devices[label];const context=await browser.newContext({...device,ignoreHTTPSErrors:true});
  await context.addInitScript(()=>{
   const decodedToken={user:{sub:'fixture-user',name:'Fixture User'},claims:{sub:'fixture-user',aud:'fixture-client',iss:'https://auth.fixture.test/',exp:Math.floor(Date.now()/1000)+3600}};
   const body={id_token:'synthetic-id-token',decodedToken,client_id:'fixture-client',access_token:'synthetic-access-token',scope:'openid profile email offline_access',audience:'fixture-api',expires_in:3600};
   localStorage.setItem('@@auth0spajs@@::fixture-client::@@user@@',JSON.stringify({id_token:body.id_token,decodedToken}));
   localStorage.setItem('@@auth0spajs@@::fixture-client::fixture-api::openid profile email offline_access',JSON.stringify({body,expiresAt:Math.floor(Date.now()/1000)+3600}));
  });
  let externalRequests=0;
  await context.route('**/*',async route=>{
   const url=new URL(route.request().url());
   if(url.origin!==origin){externalRequests++;return route.abort();}
   if(url.pathname==='/app.js')return route.fulfill({contentType:'application/javascript',body:bundle});
   if(url.pathname==='/api/me'){assert(route.request().headers().authorization?.startsWith('Bearer '));return route.fulfill({json:{name:'Fixture User'}});}
   return route.fulfill({contentType:'text/html',body:'<div id="root"></div><script src="/app.js"></script>'});
  });
  const page=await context.newPage();await page.goto(origin);await page.getByRole('heading',{name:'Signed in Fixture User',exact:true}).waitFor({timeout:5000});
  const start=performance.now();await page.reload();await page.getByRole('heading',{name:'Signed in Fixture User',exact:true}).waitFor({timeout:5000});
  const elapsed=performance.now()-start;assert(elapsed<5000);rows.push({device:label,check:'actual SDK reload from localstorage; third-party cookies blocked',pass:true,elapsed_ms:Math.round(elapsed)});
  await page.goto(origin+'/?error=access_denied&error_description=fixture-private');await page.getByRole('heading',{name:'Sign in again',exact:true}).waitFor({timeout:5000});assert(!(await page.locator('body').innerText()).includes('fixture-private'));rows.push({device:label,check:'callback error safely recovers',pass:true});
  await page.goto(origin+'/?code=fixture&state=invalid');await page.getByRole('heading',{name:'Sign in again',exact:true}).waitFor({timeout:5000});rows.push({device:label,check:'invalid state safely recovers',pass:true});
  await page.clock.install();await page.goto(origin+'/?stalled=1');await page.getByText('Opening FinDoc',{exact:true}).waitFor();await page.clock.fastForward(10001);await page.getByRole('heading',{name:'Sign in again',exact:true}).waitFor({timeout:1000});rows.push({device:label,check:'ten-second sign-in recovery',pass:true});
  rows.push({device:label,check:'no external service requests needed for authenticated reload',pass:externalRequests===0,external_requests:externalRequests});
  assert.equal(externalRequests,0);await context.close();
 }
 const out=resolve(root,'../FinDoc-eval-runs/v101-20261119');mkdirSync(out,{recursive:true});writeFileSync(resolve(out,'auth-mobile-browser.json'),JSON.stringify({mode:'offline real Auth0 SDK; synthetic cache/API only',passed:rows.filter(r=>r.pass).length,failed:rows.filter(r=>!r.pass).length,rows},null,2));console.log(`PASS: ${rows.length} mobile Auth0/browser checks; zero paid calls`);
}finally{await browser.close();}
