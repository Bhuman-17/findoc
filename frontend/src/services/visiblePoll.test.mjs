import test from 'node:test';import assert from 'node:assert/strict';
import {visiblePoll} from './visiblePoll.mjs';
import {AUTH_SESSION_OPTIONS,clearAuthCache} from '../app/authSession.mjs';
const flush=()=>new Promise(resolve=>setImmediate(resolve));
test('auth uses persistent refresh tokens and bounded authorization',()=>{assert.deepEqual(AUTH_SESSION_OPTIONS,{cacheLocation:'localstorage',useRefreshTokens:true,useRefreshTokensFallback:false,authorizeTimeoutInSeconds:8});});
test('logout clears only Auth0 data, preserving FinDoc histories',()=>{
 const items=new Map([['@@auth0spajs@@::fixture','fixture'],['a0.spajs.txs.fixture','fixture'],['findoc.board.fixture','keep'],['findoc.lastConversation.fixture','keep']]);
 const store={get length(){return items.size;},key:i=>[...items.keys()][i],removeItem:k=>items.delete(k)};
 clearAuthCache(store,store);assert.equal(items.size,2);assert.equal(items.get('findoc.board.fixture'),'keep');
});
test('polling pauses while hidden, resumes, backs off and cleans up',async()=>{
 const doc=new EventTarget();doc.visibilityState='hidden';let calls=0;let fail=true;let timers=new Map();let next=0;
 const stop=visiblePoll(async()=>{calls++;if(fail)throw Error('fixture');},{interval:1000,documentRef:doc,setTimer:(fn,ms)=>{const id=++next;timers.set(id,{fn,ms});return id;},clearTimer:id=>timers.delete(id)});
 await flush();assert.equal(calls,0);doc.visibilityState='visible';doc.dispatchEvent(new Event('visibilitychange'));await flush();assert.equal(calls,1);
 for(let i=0;i<6;i++){const [id,timer]=[...timers.entries()].at(-1);timers.delete(id);await timer.fn();}
 assert.equal([...timers.values()].at(-1).ms,30000);
 doc.visibilityState='hidden';doc.dispatchEvent(new Event('visibilitychange'));assert.equal(timers.size,0);const before=calls;
 fail=false;doc.visibilityState='visible';doc.dispatchEvent(new Event('visibilitychange'));await flush();assert.equal(calls,before+1);assert.equal([...timers.values()].at(-1).ms,1000);
 stop();assert.equal(timers.size,0);
});
