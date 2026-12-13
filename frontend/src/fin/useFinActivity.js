import {useCallback,useEffect,useReducer,useRef} from 'react';
import {finReducer,initialFinState,selectFinActivity} from './finState.js';
export default function useFinActivity() {
  const [state,dispatch]=useReducer(finReducer,initialFinState);
  const counter=useRef(0), timers=useRef(new Map()), currentIds=useRef(new Map());
  const beginFinOperation=useCallback((channel,stage='thinking',caption='')=>{
    const id=`${channel}:${++counter.current}`;
    clearTimeout(timers.current.get(channel));timers.current.delete(channel);currentIds.current.set(channel,id);
    dispatch({type:'begin',channel,id,stage,caption});return id;
  },[]);
  const updateFinOperation=useCallback((channel,id,stage,caption='')=>dispatch({type:'step',channel,id,stage,caption}),[]);
  const finishFinOperation=useCallback((channel,id,outcome,{settleMs=8000}={})=>{
    if(currentIds.current.get(channel)!==id) return;
    dispatch({type:'finish',channel,id,outcome});
    // The reducer also checks the ID and terminal status when this timer fires.
    clearTimeout(timers.current.get(channel));
    timers.current.set(channel,setTimeout(()=>dispatch({type:'release',channel,id}),settleMs));
  },[]);
  useEffect(()=>()=>{for(const timer of timers.current.values())clearTimeout(timer);},[]);
  return {finActivity:selectFinActivity(state),beginFinOperation,updateFinOperation,finishFinOperation};
}
