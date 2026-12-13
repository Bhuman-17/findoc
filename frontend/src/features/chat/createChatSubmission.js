/** Chat request orchestration. The app shell supplies current state and UI callbacks. */
import {classifyBoardIntent,createConversation,performFinAction,streamQuery} from '../../services/api';
import {boardFollowupCandidate,issuerChoices,boardFailureMessage} from '../investment/boardRouting.mjs';
import {planFinAction} from '../../fin/actionPlanner';
import {resultOutcome} from '../../fin/finState';
import {moodForStage,moodForResult} from '../../mascot/finMood';
import {publicResearchFollowup} from './publicResearchContext.mjs';
import {workspaceIntent} from './workspaceIntent.mjs';
import {applyDraft,finalizeDraft,discardDraft} from './draftMessages.mjs';

export default function createChatSubmission(context) {
  const {input, loading, voiceSubmitTimer, voice, setInput, setLoading, setStatusText, beginFinOperation, updateFinOperation, finishFinOperation, setMessages, board, documents, questionScope, selectedDocumentId, setConversationId, conversationId, setWorkspaceView, setShowQuickAsk, messages, selectedFinMetric, workspaceContext, reloadFinArtifacts, refresh, compareLeftId, compareRightId, dashboard, year, routeMode, finContext, setInspect, setTab, voiceMode, voiceAvailable}=context;
  // opts.nested: the backend front door handed this question to the Investment Board.
  const submit = async (text = input, opts = {}) => {
    // opts.scopeMode / opts.documentId: ask about one document from My reports without waiting for a state update.
    const scopeMode = opts.scopeMode || questionScope;
    const focusDocumentId = opts.documentId !== undefined ? opts.documentId : selectedDocumentId;
    const q = text.trim(); if (!q || (loading && !opts.nested)) return;
    clearTimeout(voiceSubmitTimer.current);
    if (voice.isListening) voice.stopListening().catch(()=>{});
    setInput(''); setLoading(true); setStatusText('Preparing response…');
    const operationId=beginFinOperation('query','thinking','Preparing your request');
    let boardPhase='';
    let readOnlyRequest=false;
    const draftId=`draft-${operationId}-${Date.now()}`;
    if (!opts.nested) setMessages(prev => [...prev, { role: 'user', content: q }]);
    try {
      // A new question supersedes an idle evidence choice; running ingestion stays intact.
      if(board.pendingEvidence&&!board.evidenceBusy)await board.chooseEvidence('cancel');
      // A Compare / Portfolio hand-off (forceBoard) is a Board request, never "open the Portfolio page" (live 13 Nov:
      // "Rebalance this … portfolio" navigated instead of starting the Board).
      const destination=opts.nested||opts.forceBoard?null:workspaceIntent(q);
      if(destination){
        const currentConversation=conversationId||(await createConversation()).conversation_id;
        const response=await performFinAction({action_type:'navigate_workspace',workspace:destination,conversation_id:currentConversation,
          original_query:q,scope_mode:scopeMode,selected_document_id:focusDocumentId||null,context_revision:workspaceContext.contextRevision||0});
        if(response.navigation!==destination)throw new Error('The service did not authorize the requested workspace.');
        setConversationId(currentConversation);setMessages(prev=>[...prev,{role:'assistant',content:response.answer,payload:{route:'CHAT',audit:response.audit,navigation:destination}}]);
        setWorkspaceView(destination);setShowQuickAsk(false);
        finishFinOperation('query',operationId,{mood:'neutral',label:'Workspace opened',caption:'Authorized navigation; financial source restrictions retained.'});
        await refresh();return;
      }
      // Fast candidate filter avoids model overhead for ordinary metrics; structured server intent is authoritative.
      const publicFollowup=publicResearchFollowup(q,messages,scopeMode);
      if(!publicFollowup && (opts.forceBoard || boardFollowupCandidate(q,board.run))) {
        boardPhase='intent';
        setStatusText('Checking investment strategy intent…');
        // B-32: the chat resolves "it" first; the Board classifies the resolved objective, never an earlier subject.
        const boardQuery=opts.boardQuery||q;
        const intent=await classifyBoardIntent({query:boardQuery,time_zone:Intl.DateTimeFormat().resolvedOptions().timeZone,document_ids:documents.map(d=>d.document_id),scope_mode:scopeMode,selected_document_id:focusDocumentId||null,previous_run_id:board.run?.run_id||null});
        if(intent.action && intent.action!=='evaluate' && !intent.clarification) {
          let response=intent.response_message;
          if(intent.action!=='deny') {
            if(intent.run_id!==board.run?.run_id){if(['status','trace','review','compare','summary'].includes(intent.action))await board.open(intent.run_id);else throw new Error('The selected strategy changed. Open the intended strategy and try again.');}
            if(['pause','resume'].includes(intent.action)) {
              const updated=await board.act(intent.action);
              if(!updated)throw new Error('The strategy action was not completed. Check its current status in Investment Board.');
              response=intent.action==='pause'?'Pause requested. The current step can finish before the next durable checkpoint; resume later to reuse completed tasks.':'Resumed the selected strategy from its committed checkpoint.';
            } else if(intent.action==='delete') {
              if(window.confirm(`Delete this selected investment plan?\n${board.run.request.objective}\nUploaded reports and dashboard charts remain.`)) {
                const deleted=await board.remove(intent.run_id);
                if(!deleted)throw new Error('The selected strategy was not deleted. Pause active runs first.');
                setMessages(rows=>rows.map(m=>m.payload?.board_run===deleted?{...m,content:'Investment strategy deleted.',payload:{route:'CHAT',board_deleted:true}}:m));
                response='The selected investment strategy was deleted. Uploaded annual reports and dashboard charts remain.';
              } else response='Deletion cancelled. The strategy, reports and dashboard charts remain.';
            }
          }
          setMessages(prev=>[...prev,{role:'assistant',content:response,payload:{route:'CHAT',...(!['deny','delete'].includes(intent.action)?{board_run:intent.run_id}:{})}}]);
          finishFinOperation('query',operationId,{mood:'neutral',label:'Strategy request handled',caption:'Used the selected saved strategy; no new evaluation was started.'});return;
        }
        if(intent.investment) {
          if(intent.clarification || intent.confidence<0.7) {
            intent.clarification=intent.clarification || 'Clarify the investment objective and named companies before starting the board.';
            setMessages(prev=>[...prev,{role:'assistant',content:intent.clarification,payload:{route:'CHAT',board_choices:issuerChoices(q,intent),board_run_choices:intent.run_choices}}]);
            finishFinOperation('query',operationId,{mood:'curious',label:'Clarification needed',caption:intent.clarification});return;
          }
          if(intent.source_mode==='indian_market'){
            boardPhase='start';
            const run=await board.start({objective:boardQuery,parent_run_id:intent.use_previous?board.run?.run_id:null,source_mode:'indian_market',market_preferences:intent.market_preferences,document_ids:[],scope_mode:scopeMode,selected_document_id:focusDocumentId||null,conversation_id:conversationId||null,risk_preference:intent.risk_preference||'balanced'});
            if(run?.pending_evidence){setShowQuickAsk(false);setWorkspaceView('assistant');finishFinOperation('query',operationId,{mood:'curious',label:'Financial evidence choice',caption:'Upload a matching report or continue with price history only.'});return;}
            if(run){setConversationId(run.request.conversation_id);setMessages(prev=>[...prev,{role:'assistant',content:'Investment Board is researching your company and period using available public evidence. The final summary and sources will appear here.',payload:{route:'CHAT',board_run:run.run_id}}]);}
            setWorkspaceView('board');setShowQuickAsk(false);
            finishFinOperation('query',operationId,{mood:'neutral',label:'Investment Board started',caption:'The research team is checking your request.'});return;
          }
          boardPhase='start';
          const run=await board.start({objective:boardQuery,parent_run_id:intent.use_previous?board.run?.run_id:null,document_ids:intent.document_ids,holdings:intent.holdings,scope_mode:scopeMode,
            selected_document_id:focusDocumentId||null,conversation_id:conversationId||null,horizon:intent.horizon||(intent.use_previous?board.run?.request.horizon:null)||'long-term',risk_preference:intent.risk_preference||(intent.use_previous?board.run?.request.risk_preference:null)||'all',allow_market:intent.allow_market??(intent.use_previous?Boolean(board.run?.request.allow_market):false),market_query:intent.market_query||(intent.use_previous?(board.run?.request.market_query||''):'')});
          if(run){setConversationId(run.request.conversation_id);setMessages(prev=>[...prev,{role:'assistant',content:'Investment Board started. Follow the Manager plan, specialist evidence and Critic review in your strategy.',payload:{route:'CHAT',board_run:run.run_id}}]);}
          finishFinOperation('query',operationId,{mood:'neutral',label:'Investment Board started',caption:'The research team is working.'});return;
        }
      }
      boardPhase='';
      // Typed action -> governed resolver -> durable owned widget -> persistent turn.
      const previousArtifact=[...messages].reverse().find(m=>m.payload?.artifact)?.payload?.artifact || null;
      const financialContext=[...messages].reverse().find(m=>m.payload?.audit?.financial_context)?.payload.audit.financial_context;
      const publicResearch=publicFollowup || (scopeMode==='AUTO'&&/\b(?:suzlon(?: energy)?|tata power|tata steel|tcs|tata consultancy services|adani green(?: energy)?|reliance industries|hdfc bank|microsoft|jio (?:ipo|platforms|financial(?: services)?))\b/i.test(q)&&!/\b(?:uploaded|attached|using only)\b/i.test(q));
      const action=publicResearch?null:planFinAction(q,{documents,focusDocumentId,selectedFinMetric,scopeMode,previousArtifact,financialContext});
      if (action) {
        if (action.clarification) {
          setMessages(prev=>[...prev,{role:'assistant',content:action.clarification}]);
          finishFinOperation('query',operationId,{mood:'curious',label:'Clarification needed',caption:action.clarification});
          return;
        }
        setStatusText('Resolving reported financial metrics and saving artifact…');
        updateFinOperation('query',operationId,'calculating','Resolving financial records and saving the artifact');
        const currentConversation=conversationId || (await createConversation()).conversation_id;
        if (!conversationId) setConversationId(currentConversation);
        const response=await performFinAction({
          ...action, scope_mode:scopeMode, selected_document_id:focusDocumentId||null, conversation_id:currentConversation, original_query:q,
          context_revision:workspaceContext.contextRevision || 0,
          idempotency_key:`${currentConversation.slice(0,20)}:${Date.now()}`,
        });
        setMessages(prev=>[...prev,{role:'assistant',content:response.answer,payload:{route:'ACTION',artifact:response.artifact,audit:response.audit}}]);
        await reloadFinArtifacts();
        finishFinOperation('query',operationId,resultOutcome({route:'ACTION',artifact:response.artifact}));
        await refresh();
        return;
      }
      const scopedIds = scopeMode === 'COMPARE'
        ? [compareLeftId, compareRightId].filter((id, i, arr) => id && arr.indexOf(id) === i)
        : scopeMode === 'ALL' ? documents.map(d => d.document_id) : [];
      if (scopeMode === 'COMPARE' && scopedIds.length < 2) throw new Error('Select two different reports for comparison scope.');
      let receivedResult=false;
      let boardHandoff=false;
      let handoffQuery='';
      readOnlyRequest=true;
      await streamQuery({
        message: q,
        conversation_id: conversationId,
        company_name: dashboard?.company || null,
        fiscal_year: year,
        document_id: scopeMode === 'CURRENT' ? (focusDocumentId || null) : null,
        document_ids: scopedIds,
        scope_mode: scopeMode,
        route_override: routeMode,
        workspace_context: {...finContext, contextRevision:workspaceContext.contextRevision || 0, ...(opts.boardDeclined?{board_declined:true}:{})}
      }, event => {
        if (event.type === 'draft') { setMessages(prev => applyDraft(prev, draftId, event)); return; }
        if (event.type === 'status') { setStatusText(event.message); if (moodForStage(event.stage)) updateFinOperation('query',operationId,event.stage,event.message); }
        if (event.type === 'result') {
          receivedResult=true;
          const p = event.payload;
          if (p.audit?.next_action==='investment_board' && !opts.forceBoard) { boardHandoff=true; handoffQuery=String(p.audit?.board_objective||''); }
          setConversationId(p.conversation_id); setInspect(p.route === 'CHAT' ? null : p); setTab('sources');
          // The verified answer replaces the live draft in place.
          setMessages(prev => finalizeDraft(prev, draftId, { role: 'assistant', content: p.answer, payload: p }));
          finishFinOperation('query',operationId,{...resultOutcome(p),mood:moodForResult(p)});
          if (voiceMode && voiceAvailable && p.fin?.speak !== false) {
            voice.speak(p.spoken_answer || p.answer).catch(()=>{const id=beginFinOperation('speech','speaking');finishFinOperation('speech',id,{mood:'error',label:'Voice playback failed',caption:'The written response remains available.'});});
          }
        }
        if (event.type === 'error') throw new Error(event.message);
      });
      if(!receivedResult) throw new Error('The analysis stream ended before a result was received. Please retry.');
      if(boardHandoff){
        // The Board's own intent check stays authoritative; if it declines, the
        // question is answered as research (board_declined stops a second hand-off).
        await submit(q,{nested:true,forceBoard:true,boardDeclined:true,boardQuery:handoffQuery||q});
        return;
      }
      setLoading(false); setStatusText('');
      await refresh();
    } catch (err) {
      const message=boardPhase?boardFailureMessage(err,boardPhase):`The response could not be completed: ${err.message}. Your question is kept below so you can retry.`;
      setInput(current=>current||q);
      setMessages(prev => [...discardDraft(prev, draftId), { role: 'assistant', content: message, retry_query:readOnlyRequest?q:null }]);
      finishFinOperation('query',operationId,{mood:'error',label:boardPhase?'Investment request interrupted':'Response interrupted',caption:message});
    } finally { setLoading(false); setStatusText(''); }
  };
  return submit;
}
