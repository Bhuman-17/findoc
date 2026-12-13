/** Read-only polling sleeps while hidden, never overlaps, and backs off on failure. */
export function visiblePoll(load,{interval=1500,maxInterval=30000,documentRef=globalThis.document,setTimer=setTimeout,clearTimer=clearTimeout}={}){
  let active=true,timer=null,inFlight=false,delay=interval;
  const visible=()=>documentRef?.visibilityState!=='hidden';
  const schedule=()=>{if(active&&visible())timer=setTimer(tick,delay);};
  async function tick(){
    if(!active||!visible()||inFlight)return;
    inFlight=true;
    try{await load();delay=interval;}catch{delay=Math.min(maxInterval,Math.max(interval,delay*2));}
    finally{inFlight=false;schedule();}
  }
  const foreground=()=>{clearTimer(timer);if(active&&visible()&&!inFlight)tick();};
  documentRef?.addEventListener('visibilitychange',foreground);tick();
  return()=>{active=false;clearTimer(timer);documentRef?.removeEventListener('visibilitychange',foreground);};
}
