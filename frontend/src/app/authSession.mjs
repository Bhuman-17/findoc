export const AUTH_SESSION_OPTIONS=Object.freeze({cacheLocation:'localstorage',useRefreshTokens:true,useRefreshTokensFallback:false,authorizeTimeoutInSeconds:8});
export function clearAuthCache(storage=window.localStorage,transactions=window.sessionStorage){
  for(const target of [storage,transactions]){
    const names=[];for(let i=0;i<target.length;i++){const name=target.key(i);if(name?.startsWith('@@auth0spajs@@')||name?.startsWith('a0.spajs.txs'))names.push(name);}
    names.forEach(name=>target.removeItem(name));
  }
}
export function clearCallbackError(){
  const url=new URL(window.location.href);['error','error_description','code','state'].forEach(name=>url.searchParams.delete(name));
  window.history.replaceState({},'',url.pathname+url.search+url.hash);
}
