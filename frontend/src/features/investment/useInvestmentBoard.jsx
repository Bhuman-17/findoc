import {useCallback,useEffect,useRef,useState} from 'react';
import {getBoardRuns,getBoardRun,startBoardRun,boardAction,getBoardCapabilities,deleteBoardRun,deleteInactiveBoardRuns,checkBoardEvidence,startDocumentUpload,waitForIngestionJob} from '../../services/api';
import {useFin} from '../../fin/FinProvider';
import {visiblePoll} from '../../services/visiblePoll.mjs';
export {boardCandidate} from './boardRouting.mjs';
export default function useInvestmentBoard(owner) {
  const [proposal,setProposal]=useState(null);
  const [pendingEvidence,setPendingEvidence]=useState(null),[evidenceBusy,setEvidenceBusy]=useState(false);
  const pendingRef=useRef(null);
  const remember=useCallback(value=>{pendingRef.current=value;setPendingEvidence(value);if(owner){const key=`findoc.board.evidence.${owner}`;if(value)window.localStorage.setItem(key,JSON.stringify(value));else window.localStorage.removeItem(key)}},[owner]);
  const [run,setRun]=useState(null),[history,setHistory]=useState([]),[error,setError]=useState(''),[opening,setOpening]=useState(false),[capabilities,setCapabilities]=useState({});
  const {beginFinOperation,updateFinOperation,finishFinOperation}=useFin();
  const operation=useRef(null),runRef=useRef(null),ownerRef=useRef(owner),generation=useRef(0);
  ownerRef.current=owner;
  const accept=useCallback(data=>{
    runRef.current=data;setRun(data);setError('');setHistory(old=>{const {state,events,tools,summary,financial_report,...entry}=data;return [entry,...old.filter(r=>r.run_id!==data.run_id)].sort((a,b)=>new Date(b.created_at)-new Date(a.created_at))});
    const active=['queued','running','correcting'].includes(data.status) && !data.recoverable;
    if(active){
      if(!operation.current || operation.current.run!==data.run_id) operation.current={run:data.run_id,id:beginFinOperation('board','thinking','Investment Board is starting')};
      const last=data.events?.at(-1);
      if(last) updateFinOperation('board',operation.current.id,last.stage,`${last.node.replaceAll('_',' ')} · ${last.detail.tool||last.detail.transition||'working'}`);
    } else if(operation.current){
      const mood=['completed','limited'].includes(data.status)?(data.status==='limited'?'cautious':'happy'):data.status==='failed'?'error':'neutral';
      finishFinOperation('board',operation.current.id,{mood,label:`Investment Board ${data.status}`,caption:data.state?.error||'Open the strategy to review evidence and limitations.'});operation.current=null;
    }
  },[beginFinOperation,updateFinOperation,finishFinOperation]);
  const refreshHistory=useCallback(async()=>{
    if(!owner)return;const expected=owner;const data=await getBoardRuns();
    if(ownerRef.current===expected)setHistory(data);
    return data;
  },[owner]);
  useEffect(()=>{
    ++generation.current;setProposal(null);runRef.current=null;setRun(null);setHistory([]);setError('');setOpening(false);
    if(operation.current){finishFinOperation('board',operation.current.id,{mood:'neutral',label:'Account context changed'},{settleMs:0});operation.current=null;}
    pendingRef.current=null;setPendingEvidence(null);setEvidenceBusy(false);
    if(!owner)return;
    try{const stored=JSON.parse(window.localStorage.getItem(`findoc.board.evidence.${owner}`)||'null');if(stored?.request){pendingRef.current=stored;setPendingEvidence(stored)}}catch{}
    let live=true;
    Promise.all([getBoardRuns(),getBoardCapabilities()]).then(([rows,caps])=>{
      if(!live)return;setHistory(rows);setCapabilities(caps);
      const saved=window.localStorage.getItem(`findoc.board.${owner}`);
      const chosen=rows.find(r=>r.run_id===saved)||rows[0];
      if(chosen)getBoardRun(chosen.run_id).then(data=>{if(live)accept(data)}).catch(e=>{if(live)setError(e.message)});
    }).catch(e=>{if(live)setError(e.message)});
    return()=>{live=false};
  },[owner,accept,finishFinOperation]);
  useEffect(()=>{
    if(!owner || !['queued','running','correcting'].includes(run?.status))return;
    let live=true;
    const stop=visiblePoll(async()=>{
      const current=runRef.current;
      if(!current || !['queued','running','correcting'].includes(current.status))return;
      try{const data=await getBoardRun(current.run_id);if(live&&runRef.current?.run_id===current.run_id)accept(data);}
      catch(e){if(live)setError('Connection interrupted. The saved run can be reopened.');throw e;}
    });
    return()=>{live=false;stop();};
  },[owner,accept,run?.run_id,run?.status]);
  useEffect(()=>{
    if(!owner)return;
    return visiblePoll(()=>refreshHistory(),{interval:30000});
  },[owner,refreshHistory]);
  const evidenceOperation=useRef(null);
  useEffect(()=>{
    if(evidenceBusy){
      const stage=pendingEvidence?.job?'reading':'searching';
      const caption=pendingEvidence?.progress||'Checking public financial statements';
      if(!evidenceOperation.current)evidenceOperation.current=beginFinOperation('ingestion',stage,caption);
      else updateFinOperation('ingestion',evidenceOperation.current,stage,caption);
    }else if(evidenceOperation.current){
      finishFinOperation('ingestion',evidenceOperation.current,{mood:error?'cautious':'neutral',label:error?'Report needs attention':pendingEvidence?'Waiting for evidence choice':'Evidence check finished',caption:error||'Review the current investment request.'});
      evidenceOperation.current=null;
    }
  },[evidenceBusy,pendingEvidence,error,beginFinOperation,updateFinOperation,finishFinOperation]);
  const open=useCallback(async id=>{const token=++generation.current;setOpening(true);try{const data=await getBoardRun(id);if(token!==generation.current)return;accept(data);window.localStorage.setItem(`findoc.board.${owner}`,id)}finally{if(token===generation.current)setOpening(false)}},[accept,owner]);
  const launch=useCallback(async payload=>{
    const expected=owner;const data=await startBoardRun(payload);
    if(ownerRef.current!==expected)return null;
    remember(null);setProposal(null);accept(data);window.localStorage.setItem(`findoc.board.${owner}`,data.run_id);refreshHistory().catch(()=>{});return data;
  },[owner,accept,remember,refreshHistory]);
  const start=useCallback(async payload=>{
    if(evidenceBusy)throw new Error('The financial evidence check is still running.');
    ++generation.current;const expected=owner;setError('');setEvidenceBusy(true);
    try{
      // P3.1 (2026-11-13): never block on an evidence choice. The run starts at once with public data, web
      // search and any selected reports; missing statements become limitation lines in the memo.
      return await launch(payload);
    }finally{if(ownerRef.current===expected)setEvidenceBusy(false)}
  },[owner,launch,remember,evidenceBusy]);
  const chooseEvidence=useCallback(async choice=>{
    const pending=pendingRef.current;if(!pending||evidenceBusy)return null;
    if(choice==='upload'){remember({...pending,stage:'upload'});return null}
    if(choice==='cancel'){remember(null);return null}
    setEvidenceBusy(true);setError('');const expected=owner;
    try{
      if(choice==='price_only')return await launch({...pending.request,financial_evidence_choice:'price_only'});
      const check=await checkBoardEvidence(pending.request);
      if(ownerRef.current!==expected)return null;
      if(check.ready)return await launch(pending.request);
      remember({...pending,check});return null;
    }catch(e){if(ownerRef.current===expected)setError(e.message);return null}
    finally{if(ownerRef.current===expected)setEvidenceBusy(false)}
  },[owner,evidenceBusy,remember,launch]);
  const uploadEvidence=useCallback(async(symbol,file,documentId)=>{
    const pending=pendingRef.current;if(!pending||evidenceBusy)return null;
    const expected=owner;setEvidenceBusy(true);setError('');
    try{
      let uid=documentId;
      if(!uid){
        const job=pending.job?.symbol===symbol?pending.job:await startDocumentUpload(file);
        if(ownerRef.current!==expected)return null;
        const saved={...pending,job:{job_id:job.job_id,symbol},progress:'Uploading and extracting your report...'};
        remember(saved);
        const result=await waitForIngestionJob(job.job_id,progress=>{if(ownerRef.current===expected&&pendingRef.current?.job?.job_id===job.job_id)remember({...pendingRef.current,progress:progress.message})});
        if(ownerRef.current!==expected)return null;
        uid=result.result?.document_uid;
        if(!uid)throw new Error('The upload finished without a document identifier. Your request is preserved.');
      }
      const request={...pending.request,document_ids:[],market_preferences:{...pending.request.market_preferences,report_documents:{...pending.request.market_preferences.report_documents,[symbol]:uid}}};
      // Retain the completed job/UID even if extraction or issuer checks fail.
      remember({...pendingRef.current,job:null,progress:'Checking company identity and financial metrics...',lastDocumentId:uid});
      // The uploaded report is primary evidence; anything it lacks becomes a limitation, never a stop (P3.1).
      if(ownerRef.current!==expected)return null;
      return await launch(request);
    }catch(e){if(ownerRef.current===expected)setError(e.message);return null}
    finally{if(ownerRef.current===expected)setEvidenceBusy(false)}
  },[owner,evidenceBusy,remember,launch]);
  const act=useCallback(async action=>{try{if(opening)throw new Error('Wait for the selected strategy to load.');const id=runRef.current?.run_id;if(!id)return;const data=await boardAction(id,action);if(runRef.current?.run_id===id)accept(data);await refreshHistory();return data}catch(e){setError(e.message)}},[accept,refreshHistory,opening]);
  const remove=useCallback(async(target)=>{
    const id=target||runRef.current?.run_id,expected=owner;if(!id||opening)return;
    const token=++generation.current;setOpening(true);setError('');
    try {
      await deleteBoardRun(id);
      if(ownerRef.current!==expected)return;
      if(runRef.current?.run_id===id){
        runRef.current=null;setRun(null);
        if(operation.current){finishFinOperation('board',operation.current.id,{mood:'neutral',label:'Strategy deleted'},{settleMs:0});operation.current=null;}
      }
      setHistory(rows=>rows.filter(row=>row.run_id!==id));
      if(window.localStorage.getItem(`findoc.board.${owner}`)===id)window.localStorage.removeItem(`findoc.board.${owner}`);
      return id;
    }catch(e){if(ownerRef.current===expected)setError(e.message)}finally{if(token===generation.current)setOpening(false)}
  },[owner,opening,finishFinOperation]);
  const removeInactive=useCallback(async()=>{
    const expected=owner;if(opening)return;setOpening(true);setError('');++generation.current;
    try{
      const result=await deleteInactiveBoardRuns();if(ownerRef.current!==expected)return;
      const deleted=new Set(result.deleted_ids);
      if(deleted.has(runRef.current?.run_id)){runRef.current=null;setRun(null);window.localStorage.removeItem(`findoc.board.${owner}`)}
      setHistory(rows=>rows.filter(row=>!deleted.has(row.run_id)));await refreshHistory();return result.deleted_ids;
    }catch(e){if(ownerRef.current===expected)setError(e.message)}finally{if(ownerRef.current===expected)setOpening(false)}
  },[owner,opening,refreshHistory]);
  // v1 "+ New question": close the open memo (the run itself stays in history).
  const clear=useCallback(()=>{++generation.current;runRef.current=null;setRun(null);setProposal(null);setError('');window.localStorage.removeItem(`findoc.board.${owner}`)},[owner]);
  return {pendingEvidence,evidenceBusy,chooseEvidence,uploadEvidence,removeInactive,proposal,propose:setProposal,opening,run,history,error,capabilities,open,start,act,remove,refreshHistory,setError,clear};
}
