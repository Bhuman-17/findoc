import {useEffect,useState} from 'react';
import {clearAuthCache,clearCallbackError} from './authSession.mjs';
export default function AuthSessionBoundary({auth,children}){
  const [expired,setExpired]=useState(false),[retryError,setRetryError]=useState(false);
  const callbackError=new URLSearchParams(window.location.search).has('error');
  useEffect(()=>{setExpired(false);if(!auth.isLoading)return;const timer=setTimeout(()=>setExpired(true),10000);return()=>clearTimeout(timer);},[auth.isLoading]);
  const retry=async()=>{setRetryError(false);clearAuthCache();clearCallbackError();try{await auth.loginWithRedirect({authorizationParams:{prompt:'login'}});}catch{setRetryError(true);}};
  if(expired||auth.error||callbackError)return <main className="login-shell"><section className="login-card" role="alert"><h1>Sign in again</h1><p>Your sign-in could not be completed. Please start a fresh session.</p><button onClick={retry}>Sign in again</button>{retryError&&<p>Sign-in is unavailable right now. Please retry shortly.</p>}</section></main>;
  return children;
}
