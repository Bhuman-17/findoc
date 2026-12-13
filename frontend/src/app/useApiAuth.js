import {useLayoutEffect} from 'react';
import {configureAuth} from '../services/api';

/** Install authentication before child passive effects start protected reads. */
export default function useApiAuth(auth){
  useLayoutEffect(()=>{
    configureAuth(async()=>{
      if(!auth.isAuthenticated)return null;
      try{return await auth.getAccessTokenSilently();}catch{return null;}
    });
  },[auth.isAuthenticated,auth.getAccessTokenSilently]);
}
