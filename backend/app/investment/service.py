"""Durable execution coordinator. Leases prevent simultaneous resume workers."""
import os
import time
import uuid
import threading
from concurrent.futures import ThreadPoolExecutor
from sqlalchemy import select, update, and_, or_
from sqlalchemy.orm import defer
from app.db.session import SessionLocal
from app.db.models import Conversation, Message
from app.core.settings import settings
from app.services.llm_service import llm_service
from .models import BoardRun, BoardEvent, BoardToolCall, BoardCheckpoint
from .tools import owned_run, authorize_documents, event
from .graph import build_graph
from .policy import policy
from .prompts import prompt_metadata
from .observability import observation, CURRENT_RUN

workers=ThreadPoolExecutor(max_workers=6,thread_name_prefix='findoc-investment')   # waiting runs hold a queue ticket
TERMINAL={'completed','limited','needs_review','failed','cancelled'}

def qa_enabled(): return settings.app_env.lower()=='development' and os.getenv('FINDOC_BOARD_QA')=='1'

def serialize(row,include_state=True):
    result={'run_id':row.run_id,'status':row.status,'saved':row.saved,'request':row.request_json,
        'created_at':row.created_at.isoformat(),'updated_at':row.updated_at.isoformat(),
        'recoverable':row.status=='paused' or (row.status in ('running','queued') and time.time()-(row.heartbeat or 0)>90) or row.status=='failed'}
    if row.status=='queued':
        from app.services import heavy_queue
        result['queue']=heavy_queue.position(row.run_id)
    if include_state:result['state']=row.state_json
    return result

_REPORT_REF=__import__('re').compile(r"\b(?:uploaded|attached|linked|added)\b.*\b(?:report|document|pdf|filing)\b|\b(?:this|my|the) (?:report|annual report|pdf|filing)\b",__import__('re').I)


def bind_user_report(owner,payload,read_all=False):
    """P3.3: "I've uploaded/linked this report, I want to invest ₹5 lakh" -> the report is primary evidence.
    The selected document (or the latest upload when the question refers to it) is bound to its company's symbol
    by name; an unmatched report is still read by Document Intelligence, never guessed into another company."""
    import re
    from .universe import UNIVERSE
    from app.services.chat_agent import named_companies
    prefs=payload.setdefault('market_preferences',{}) or {}
    bound=dict(prefs.get('report_documents') or {})
    uid=payload.get('selected_document_id')
    with SessionLocal() as db:
        from app.db.models import DocumentRecord
        if not uid and _REPORT_REF.search(payload.get('objective') or ''):
            latest=db.scalar(select(DocumentRecord).where(DocumentRecord.owner_sub==owner,DocumentRecord.status=='processed')
                             .order_by(DocumentRecord.created_at.desc()))
            uid=latest.document_uid if latest else None
        if not uid or uid in bound.values():return
        doc=db.scalar(select(DocumentRecord).where(DocumentRecord.document_uid==uid))
        if doc is None or (not read_all and doc.owner_sub not in (owner,'demo-public')) or doc.owner_sub=='demo-public':return
        norm=lambda v:re.sub(r'[^a-z0-9]','',(v or '').lower()).replace('limited','').replace('ltd','')
        target=norm(doc.company_name)
        symbol=next((s for s,row in UNIVERSE.items() if target and norm(row.get('name'))==target),None)
        if symbol is None:
            from .report_sources import document_identity
            for s in prefs.get('symbols') or []:
                if s in UNIVERSE and document_identity(db,doc,s):symbol=s;break
    if symbol is None:
        payload['_unbound_reports']=[uid]
        return
    symbols=list(prefs.get('symbols') or [])
    if not named_companies(payload.get('objective') or ''):symbols=[symbol]
    elif symbol not in symbols:symbols=(symbols+[symbol])[:5]
    bound[symbol]=uid
    prefs['symbols']=symbols;prefs['report_documents']=bound
    payload['market_preferences']=prefs
    payload['document_ids']=list(dict.fromkeys(bound.values()))


def create(owner,request,read_all=False):
    from app.services.guardrails import financial_guardrails
    security=financial_guardrails.check_security(request.objective)
    if not security.allowed:raise ValueError(security.reason)
    if (request.qa_scenario!='none' or request.qa_reasoning_fixture) and not qa_enabled(): raise ValueError('Controlled QA scenarios are disabled')
    payload=request.model_dump(mode='json')
    from app.services.user_memory import attach_profile
    payload=attach_profile(owner,payload,request.model_fields_set)
    payload['_financial_evidence_version']=3
    if settings.board_v2 and payload.get('source_mode')=='indian_market' and not request.qa_reasoning_fixture and request.qa_scenario=='none':
        payload['_engine']='v2'
        bind_user_report(owner,payload,read_all)
    payload['_prompt_versions']=prompt_metadata()
    with SessionLocal() as db:
        docs=authorize_documents(db,owner,payload['document_ids'],read_all)
        if payload.get('parent_run_id'):
            parent=owned_run(db,owner,payload['parent_run_id'])
            authorize_documents(db,owner,parent.request_json['document_ids'],read_all)
            assert_parent_scope(payload,parent.request_json)
            same_companies=payload['source_mode']==parent.request_json.get('source_mode','reports') and set(payload['document_ids'])==set(parent.request_json['document_ids']) and (payload.get('market_preferences') or {}).get('symbols')==(parent.request_json.get('market_preferences') or {}).get('symbols')
            if same_companies and 'demand_shock_pct' not in request.model_fields_set:
                payload['demand_shock_pct']=parent.request_json.get('demand_shock_pct')
        if payload.get('source_mode')=='indian_market':
            from .report_sources import validate_bindings
            validate_bindings(payload['market_preferences'],docs,db)
        if payload.get('conversation_id'):
            conv=db.scalar(select(Conversation).where(Conversation.conversation_uid==payload['conversation_id'],Conversation.user_sub==owner))
            if not conv: raise PermissionError('Conversation not found')
        else:
            conv=Conversation(conversation_uid=uuid.uuid4().hex,user_sub=owner,title=payload['objective'][:70],company_name='Indian markets' if payload.get('source_mode')=='indian_market' else ' / '.join(d.company_name for d in docs))
            db.add(conv);db.flush();payload['conversation_id']=conv.conversation_uid
        payload['_read_all']=read_all
        run_id=uuid.uuid4().hex
        row=BoardRun(run_id=run_id,owner_sub=owner,status='queued',request_json=payload,state_json={},heartbeat=0)
        db.add(row)
        db.add(Message(conversation_id=conv.id,role='user',content=payload['objective']))
        db.add(Message(conversation_id=conv.id,role='assistant',content='Investment Board started. Open the strategy to follow actual tasks and evidence.',route='CHAT',payload={'route':'CHAT','board_run':run_id}))
        db.commit();result=serialize(row)
    submit(owner,run_id)
    return result

def submit(owner,run_id):
    if settings.board_execution_mode == 'external':
        with SessionLocal() as db:
            row=db.scalar(select(BoardRun).where(BoardRun.run_id==run_id,BoardRun.owner_sub==owner).with_for_update())
            if row is None:raise PermissionError('Investment run not found')
            if row.status in ('completed','limited','needs_review','cancelled'):raise ValueError('This run has ended; create a new evaluation')
            if row.lease and row.heartbeat>=time.time()-90:raise ValueError('This run already has an active execution worker')
            row.request_json={**row.request_json,'_execution_backend':'external','_worker_namespace':settings.board_worker_namespace}
            row.status='queued';row.lease=None;row.pause_requested=False
            row.state_json={**(row.state_json or {}),'error':''};db.commit()
        return
    lease=uuid.uuid4().hex
    with SessionLocal() as db:
        row=owned_run(db,owner,run_id)
        if row.status in ('completed','limited','needs_review','cancelled'): raise ValueError('This run has ended; create a new evaluation')
        changed=db.execute(update(BoardRun).where(BoardRun.run_id==run_id,BoardRun.owner_sub==owner,
            (BoardRun.lease.is_(None)) | (BoardRun.heartbeat<time.time()-90)).values(lease=lease,heartbeat=time.time(),status='running',pause_requested=False,state_json={**(row.state_json or {}),'error':''})).rowcount
        db.commit()
        if not changed: raise ValueError('This run already has an active execution worker')
    workers.submit(execute,owner,run_id,lease)

from app.db.scope import owner_task

@owner_task
def execute(owner,run_id,lease):
    """One heavy job at a time: the run waits its turn (status 'queued', heartbeat kept fresh) and can be stopped
    while it waits."""
    from app.services import heavy_queue
    with SessionLocal() as db:
        row=owned_run(db,owner,run_id)
        engine=(row.request_json or {}).get('_engine')
        row.status='queued';db.commit()
    def stopping():
        with SessionLocal() as db:
            row=owned_run(db,owner,run_id)
            return bool(row.pause_requested or row.lease!=lease)
    def waiting(_pos):
        with SessionLocal() as db:
            row=owned_run(db,owner,run_id)
            if row.lease==lease:row.heartbeat=time.time();db.commit()
    with heavy_queue.slot('board',owner,run_id,should_stop=stopping,on_wait=waiting) as ok:
        with SessionLocal() as db:
            row=owned_run(db,owner,run_id)
            if row.lease!=lease:return
            if not ok:
                row.status='cancelled' if (row.request_json or {}).get('_stop_requested') or not row.pause_requested else 'paused'
                row.lease=None;db.commit();return
            row.status='running';row.heartbeat=time.time();db.commit()
        if engine=='v2':
            return execute_v2(owner,run_id,lease)
        return execute_v1(owner,run_id,lease)


def _v2_summary(request,state,status):
    memo=state.get('memo') or {}
    answer=memo.get('answer') or ('The Investment Board is still working.' if status in ('queued','running') else 'The Investment Board stopped before writing its memo.')
    return {'question':request.get('objective',''),'answer':answer,'status':status,'evidence_note':'','assumptions':[],'allocations':[],
            'estimates':[],'v2':True,'view_label':memo.get('view_label'),'mix':memo.get('mix') or []}


def execute_v2(owner,run_id,lease):
    """Board v2: parallel waves (LangGraph Send), 12 agents, memo. Progress is saved after every superstep; Pause/Stop
    are honoured between waves. A paused v2 run restarts from the plan on resume (its data calls are cached)."""
    from .v2 import engine as v2
    tracker=llm_service.begin_usage_tracking();start=time.perf_counter()
    run_token=CURRENT_RUN.set(run_id)
    trace_context=observation('board.run',run_id=run_id,request_id=run_id,engine='v2')
    trace=trace_context.__enter__()
    try:
        with SessionLocal() as db:
            row=owned_run(db,owner,run_id)
            if row.lease!=lease:return
            request=dict(row.request_json)
            authorize_documents(db,owner,request['document_ids'],False)
            row.state_json={'engine':'v2','state_version':v2.STATE_VERSION,'status':'running','trace_id':trace.trace_id,'started':time.time()};db.commit()
        from app.db.scope import PRINCIPAL
        def stop():
            PRINCIPAL.set(owner)
            with SessionLocal() as db:
                row=owned_run(db,owner,run_id)
                return bool(row.pause_requested or row.lease!=lease)
        def on_event(agent,status,**detail):
            PRINCIPAL.set(owner)
            try:event(owner,run_id,agent,'focused',transition=status,engine='v2',**{k:v for k,v in detail.items() if v is not None})
            except Exception:pass
        def on_state(state):
            PRINCIPAL.set(owner)
            with SessionLocal() as db:
                row=owned_run(db,owner,run_id)
                if row.lease!=lease:return
                row.state_json={**state,'usage':llm_service.usage_snapshot(),'trace_id':trace.trace_id,
                                'elapsed_session_seconds':round(time.perf_counter()-start,3)}
                row.heartbeat=time.time();db.commit()
        state=v2.run(owner,run_id,request,on_event=on_event,on_state=on_state,stop=stop)
        with SessionLocal() as db:
            row=owned_run(db,owner,run_id)
            if row.lease!=lease:return
            if state.get('status')=='cancelled':
                row.status='cancelled' if (row.request_json or {}).get('_stop_requested') or not row.pause_requested else 'paused'
            else:
                row.status=state.get('status') if state.get('status') in TERMINAL else 'failed'
            row.lease=None
            row.state_json={**state,'usage':llm_service.usage_snapshot(),'trace_id':trace.trace_id,
                            'elapsed_session_seconds':round(time.perf_counter()-start,3)}
            summary=_v2_summary(request,row.state_json,row.status)
            conv=db.scalar(select(Conversation).where(Conversation.conversation_uid==request.get('conversation_id'),Conversation.user_sub==owner))
            if conv:
                for message in db.scalars(select(Message).where(Message.conversation_id==conv.id,Message.role=='assistant')):
                    if (message.payload or {}).get('board_run')==run_id:
                        message.content=summary['answer']
            db.commit()
        trace.update(metadata={'run_id':run_id,'status':row.status,'engine':'v2'})
        event(owner,run_id,'coordinator','verifying',transition='persisted',status=row.status,engine='v2')
    except Exception as exc:
        with SessionLocal() as db:
            row=owned_run(db,owner,run_id)
            if row.lease==lease:
                row.status='failed';row.lease=None
                row.state_json={**(row.state_json or {}),'error':f'{type(exc).__name__}: the run stopped; start it again to retry.',
                                'usage':llm_service.usage_snapshot(),'elapsed_session_seconds':round(time.perf_counter()-start,3)};db.commit()
        trace.update(metadata={'run_id':run_id,'status':'failed','error_type':type(exc).__name__},level='ERROR',status_message=type(exc).__name__)
        event(owner,run_id,'coordinator','focused',transition='failed',error_type=type(exc).__name__,engine='v2')
    finally:
        llm_service.end_usage_tracking(tracker)
        trace_context.__exit__(None,None,None)
        CURRENT_RUN.reset(run_token)


def execute_v1(owner,run_id,lease):
    tracker=llm_service.begin_usage_tracking();start=time.perf_counter()
    limits=policy()
    run_token=CURRENT_RUN.set(run_id)
    trace_context=observation('board.run',run_id=run_id,request_id=run_id)
    trace=trace_context.__enter__()
    from .agents import MODEL_DEADLINE,MODEL_PAUSE_CHECK,BoardPauseRequested
    deadline_token=MODEL_DEADLINE.set(time.time()+limits.run_timeout)
    def pause_check():
        with SessionLocal() as db:
            row=owned_run(db,owner,run_id)
            return row.pause_requested or row.lease!=lease
    pause_token=MODEL_PAUSE_CHECK.set(pause_check)
    heartbeat_stop=threading.Event()
    def heartbeat():
        from app.db.scope import PRINCIPAL
        PRINCIPAL.set(owner)
        while not heartbeat_stop.wait(10):
            try:
                with SessionLocal() as db:
                    db.execute(update(BoardRun).where(BoardRun.run_id==run_id,BoardRun.owner_sub==owner,BoardRun.lease==lease).values(heartbeat=time.time()))
                    db.commit()
            except Exception:
                # A temporary database outage must not expose credentials through error traces.
                continue
    heartbeat_thread=threading.Thread(target=heartbeat,daemon=True,name='board-lease-heartbeat');heartbeat_thread.start()
    try:
        with SessionLocal() as db:
            row=owned_run(db,owner,run_id)
            if row.lease!=lease: return
            request=dict(row.request_json)
            # Persisted request flags are historical data, not authorization.
            # Recheck ownership before reading/reusing any graph checkpoint.
            authorize_documents(db,owner,request['document_ids'],False)
            previous=dict(row.state_json or {});sessions=list(previous.get('usage_sessions',[]))
            if previous.get('usage',{}).get('llm_calls'): sessions.append(previous['usage'])
            row.state_json={**previous,'usage_sessions':sessions,'usage':{},'trace_id':trace.trace_id}
            db.commit()
        graph=build_graph(owner,run_id,request,False,execution_lease=lease)
        config={'configurable':{'thread_id':run_id,'board_deadline':time.time()+limits.run_timeout},'recursion_limit':limits.max_steps}
        checkpoint=graph.get_state(config)
        if checkpoint.values:
            seed=None
        else: seed={'run_id':run_id,'request':request,'started':time.time()}
        for step in range(limits.max_steps):
            with SessionLocal() as db:
                row=owned_run(db,owner,run_id)
                if row.lease!=lease: return
                if row.pause_requested:
                    row.status='paused';row.lease=None;db.commit()
                    event(owner,run_id,'coordinator','focused',transition='paused',checkpoint_committed=True);return
                row.heartbeat=time.time();db.commit()
            graph.invoke(seed,config,durability="sync");seed=None
            snapshot=graph.get_state(config);state=dict(snapshot.values)
            with SessionLocal() as db:
                row=owned_run(db,owner,run_id)
                if row.lease!=lease: return
                current_usage=llm_service.usage_snapshot()
                # On resume, retain earlier accounting in a separate measured session ledger.
                sessions=(row.state_json or {}).get('usage_sessions',[])
                state['usage']=current_usage;state['usage_sessions']=sessions;state['trace_id']=trace.trace_id
                state['elapsed_session_seconds']=round(time.perf_counter()-start,3)
                row.state_json=state;row.heartbeat=time.time()
                if not snapshot.next:
                    row.status=state.get('status','failed');row.lease=None
                    if row.status not in TERMINAL: row.status='failed'
                    from .summary import user_summary,summary_text
                    summary=user_summary(request,state,row.status)
                    conv=db.scalar(select(Conversation).where(Conversation.conversation_uid==request.get('conversation_id'),Conversation.user_sub==owner))
                    if conv:
                        for message in db.scalars(select(Message).where(Message.conversation_id==conv.id,Message.role=='assistant')):
                            if (message.payload or {}).get('board_run')==run_id:
                                message.content=summary_text(summary)
                    db.commit()
                    trace.update(metadata={'run_id':run_id,'status':row.status})
                    event(owner,run_id,'coordinator','verifying',transition='persisted',status=row.status,checkpoint_committed=True)
                    return
                if request.get('qa_scenario')=='interrupt_once' and state.get('current')=='fundamental' and state.get('tasks',{}).get('fundamental',{}).get('status')=='validated' and not state.get('qa_interrupted'):
                    graph.update_state(config,{'qa_interrupted':True})
                    state['qa_interrupted']=True;row.state_json=state;row.status='paused';row.lease=None;db.commit()
                    event(owner,run_id,'coordinator','focused',qa_fixture='Controlled interruption after committed fundamental validation');return
                db.commit()
        raise RuntimeError('Coordinator step budget exhausted')
    except BoardPauseRequested:
        with SessionLocal() as db:
            row=owned_run(db,owner,run_id)
            if row.lease==lease:
                row.status='paused';row.lease=None
                row.state_json={**(row.state_json or {}),'usage':llm_service.usage_snapshot(),'elapsed_session_seconds':round(time.perf_counter()-start,3)}
                db.commit()
        event(owner,run_id,'coordinator','focused',transition='paused',in_flight_model_cancelled=True,checkpoint_committed=True)
    except Exception as exc:
        # Sanitized categories only; SDK exceptions can contain provider URLs and request data.
        with SessionLocal() as db:
            row=owned_run(db,owner,run_id)
            if row.lease==lease:
                row.status='failed';row.lease=None
                row.state_json={**(row.state_json or {}),'error':f'{type(exc).__name__}: execution stopped; retry resumes the committed checkpoint.',
                    'usage':llm_service.usage_snapshot(),'elapsed_session_seconds':round(time.perf_counter()-start,3)};db.commit()
        trace.update(metadata={'run_id':run_id,'status':'failed','error_type':type(exc).__name__},level='ERROR',status_message=type(exc).__name__)
        event(owner,run_id,'coordinator','focused',transition='failed',error_type=type(exc).__name__,validation_reason=str(exc)[:350] if type(exc) is ValueError else 'External service or execution failure')
    finally:
        heartbeat_stop.set();heartbeat_thread.join(timeout=1)
        llm_service.end_usage_tracking(tracker)
        MODEL_DEADLINE.reset(deadline_token)
        MODEL_PAUSE_CHECK.reset(pause_token)
        trace_context.__exit__(None,None,None)
        CURRENT_RUN.reset(run_token)

def detail(owner,run_id,read_all=False):
    with SessionLocal() as db:
        row=owned_run(db,owner,run_id)
        # Never leak retained source evidence after document access was revoked/deleted.
        authorize_documents(db,owner,row.request_json['document_ids'],read_all)
        result=serialize(row)
        result['events']=[{'id':e.id,'node':e.node,'stage':e.stage,'detail':{k:v for k,v in e.detail.items() if k not in ('observation','arguments')},'at':e.created_at.isoformat()} for e in db.scalars(select(BoardEvent).where(BoardEvent.run_id==run_id,BoardEvent.owner_sub==owner).order_by(BoardEvent.id))]
        result['tools']=[{'id':t.id,'tool':t.tool,'arguments':t.arguments,'observation':t.observation,'elapsed_ms':t.elapsed_ms} for t in db.scalars(select(BoardToolCall).where(BoardToolCall.run_id==run_id,BoardToolCall.owner_sub==owner).order_by(BoardToolCall.id))]
        result['checkpoint_count']=len(list(db.scalars(select(BoardCheckpoint.id).where(BoardCheckpoint.run_id==run_id,BoardCheckpoint.owner_sub==owner))))
        if (row.request_json or {}).get('_engine')=='v2':
            result['summary']=_v2_summary(row.request_json,row.state_json or {},row.status)
            return result
        from .summary import user_summary
        result['summary']=user_summary(row.request_json,row.state_json or {},row.status)
        from app.core.settings import settings
        if settings.board_research_report_enabled:
            from .report import build_report
            result['financial_report']=build_report(row.request_json,row.state_json or {},result['summary']['answer'])
        if row.request_json.get('parent_run_id'):
            prior=db.get(BoardRun,row.request_json['parent_run_id'])
            if prior is None:
                result['comparison']={'allocations':[],'message':'The earlier investment plan was deleted. Its before/after comparison is unavailable; this plan and its evidence remain accessible.'}
            else:
                if prior.owner_sub!=owner:raise PermissionError('Investment run not found')
                authorize_documents(db,owner,prior.request_json['document_ids'],read_all)
                assert_parent_scope(row.request_json,prior.request_json)
                result['comparison']=compare_assessments(serialize(prior),result)
        return result


def recover_qa_provider(owner,run_id):
    if not qa_enabled(): raise ValueError('Controlled QA scenarios are disabled')
    with SessionLocal() as db:
        row=owned_run(db,owner,run_id)
        if row.lease or row.request_json.get('qa_scenario')!='provider_outage':
            raise ValueError('Only an inactive controlled provider-outage run can be recovered')
        request={**row.request_json,'_qa_provider_recovered':True}
        authorize_documents(db,owner,request['document_ids'],False)
        row.request_json=request;row.status='paused';db.commit()
    graph=build_graph(owner,run_id,request,False)
    config={'configurable':{'thread_id':run_id}}
    state=graph.get_state(config).values
    if not state.get('tasks') or not state.get('findings',{}).get('fundamental',{}).get('validated'):
        raise ValueError('Fundamental checkpoint is not available yet')
    tasks={name:{**task,'status':'validated' if name=='fundamental' else 'pending'} for name,task in state['tasks'].items()}
    graph.update_state(config,{'tasks':tasks,'findings':{'fundamental':state['findings']['fundamental']},'status':'correcting','issues':[],
        'started':time.time()},as_node='manager_plan')
    event(owner,run_id,'coordinator','searching',qa_fixture='Controlled provider restored; reuse validated fundamental checkpoint')
    submit(owner,run_id)


def command_message(owner,run_id,command,read_all=False):
    """Read only actual owned run records; no inferred history or hidden reasoning."""
    run=detail(owner,run_id,read_all)
    if command=='summary':
        from .summary import summary_text
        return summary_text(run['summary'])
    state=run['state'];tasks=state.get('tasks',{})
    lines=[f"Selected strategy: {run['request']['objective']}",f"Status: {run['status']}; created {run['created_at']}; {run['checkpoint_count']} durable checkpoints."]
    for name,task in tasks.items():
        attempts=task.get('attempts',0)
        lines.append(f"{name.title()}: {task.get('status','pending')}; attempts {attempts}, repeated attempts {max(0,attempts-1)}.")
    if command=='trace':
        names=list(dict.fromkeys(t['tool'] for t in run['tools']))
        lines.append('Recorded tools: '+(', '.join(names) or 'none yet')+'.')
        lines.append('Workflow: Manager plan -> delegated specialists -> verification -> Manager assessment -> Critic -> final result or correction.')
        lines.append('These are persisted actions and validation outcomes, not private model reasoning. Expand Execution graph & trace for individual events.')
    if command in ('trace','review'):
        critique=state.get('critique',{})
        lines.append('Critic: '+str(critique.get('assessment','No Critic decision recorded yet.')))
        issues=critique.get('issues',[]) or state.get('issues',[])
        lines.extend('Recorded issue: '+str(x) for x in issues)
        lines.extend('Evidence gap: '+str(x) for x in run.get('summary',{}).get('limitations',[]))
    if command=='compare':
        if run.get('comparison'):lines.append(run['comparison']['message'])
        else:
            from .checkpointer import OwnedCheckpointSaver
            saver=OwnedCheckpointSaver(owner,run_id)
            versions=[]
            for item in reversed(list(saver.list({'configurable':{'thread_id':run_id}},limit=100))):
                v=item.checkpoint.get('channel_values',{})
                draft=v.get('draft') or {}
                if draft and (not versions or draft!=versions[-1][1]):versions.append((item.config['configurable']['checkpoint_id'],draft,v.get('corrections',0)))
            if len(versions)<2:
                lines.append('No distinct before/after assessment versions are recorded in this strategy. I cannot invent a risk reassessment. Create the revised evaluation or select the corrected run to compare.')
            else:
                first,last=versions[0],versions[-1]
                lines.extend([f"Earlier checkpoint {first[0]} (correction round {first[2]}): {first[1].get('recommendation','')}",f"Latest checkpoint {last[0]} (correction round {last[2]}): {last[1].get('recommendation','')}"])
                a=first[1].get('allocation',{});b=last[1].get('allocation',{})
                lines.append('Allocation observations '+('are unchanged.' if a==b else 'changed; inspect the earlier and latest structured strategy evidence.'))
                lines.append('Recorded correction reasons: '+('; '.join(str(e['detail'].get('issues')) for e in run['events'] if e['detail'].get('issues')) or 'no concrete issue recorded'))
    if command=='status':
        pending=[n for n,t in tasks.items() if t.get('status')!='validated']
        lines.append('Unfinished specialist tasks: '+(', '.join(pending) or 'none')+'.')
        lines.append('A completed analysis is not restarted. Paused or failed runs can resume from their committed checkpoint.')
    if command=='delete':lines.append('Deletion requires confirmation and applies only to this selected plan. Uploaded reports and dashboard charts remain.')
    return '\n\n'.join(lines)


def saved_runs_yesterday(owner,time_zone,scope_mode='AUTO',selected_document_id=None,read_all=False,now=None):
    """Calendar-day lookup in the caller's zone, limited to owned saved evidence."""
    from datetime import datetime,time as day_time,timedelta,timezone
    from zoneinfo import ZoneInfo,ZoneInfoNotFoundError
    try:zone=ZoneInfo(time_zone)
    except (ZoneInfoNotFoundError,ValueError):raise ValueError('Choose a valid time zone.') from None
    target=(now or datetime.now(timezone.utc)).astimezone(zone).date()-timedelta(days=1)
    start=datetime.combine(target,day_time.min,zone).astimezone(timezone.utc)
    end=datetime.combine(target+timedelta(days=1),day_time.min,zone).astimezone(timezone.utc)
    choices=[]
    with SessionLocal() as db:
        saved_stamp=BoardRun.request_json['_saved_at'].as_string()
        day_filter=or_(and_(saved_stamp.is_not(None),saved_stamp>=start.isoformat(),saved_stamp<end.isoformat()),and_(saved_stamp.is_(None),BoardRun.created_at>=start,BoardRun.created_at<end))
        rows=db.scalars(select(BoardRun).options(defer(BoardRun.state_json)).where(BoardRun.owner_sub==owner,BoardRun.saved.is_(True),day_filter))
        for row in rows:
            req=row.request_json
            if scope_mode=='CURRENT' and (not selected_document_id or req.get('source_mode')=='indian_market' or set(req['document_ids'])!={selected_document_id}):continue
            try:authorize_documents(db,owner,req['document_ids'],read_all)
            except PermissionError:continue
            matched=datetime.fromisoformat(req['_saved_at']) if req.get('_saved_at') else row.created_at
            if matched.tzinfo is None:matched=matched.replace(tzinfo=timezone.utc)
            choices.append({'run_id':row.run_id,'title':req['objective'],'created_at':row.created_at.isoformat(),'status':row.status,
                'matched_at':matched.astimezone(timezone.utc).isoformat(),'date_basis':'recorded save time' if req.get('_saved_at') else 'creation time (legacy save date unavailable)'})
    choices.sort(key=lambda r:r['matched_at'],reverse=True)
    return target.isoformat(),choices[:5]


def compare_assessments(before,after):
    """Deterministic comparison of two explicitly linked, authorized saved runs."""
    old=before['request'];new=after['request'];a=(before.get('state',{}).get('draft') or {}).get('allocation') or {};b=(after.get('state',{}).get('draft') or {}).get('allocation') or {}
    changes=[]
    for key in ('risk_preference','horizon','holdings','document_ids','demand_shock_pct'):
        if old.get(key)!=new.get(key):changes.append({'field':key,'before':old.get(key),'after':new.get(key)})
    for key in ('symbols','horizon_months','investment_amount','weights'):
        x=(old.get('market_preferences') or {}).get(key);y=(new.get('market_preferences') or {}).get(key)
        if x!=y:changes.append({'field':key,'before':x,'after':y})
    old_rows=[r for r in a.get('scenarios',[]) if r.get('feasible')];new_rows=[r for r in b.get('scenarios',[]) if r.get('feasible')]
    pairs=[]
    for row in new_rows:
        previous=next((r for r in old_rows if r['name']==row['name']),None)
        if previous is None and len(old_rows)==len(new_rows)==1:previous=old_rows[0]
        if previous is None:continue
        key=lambda h:h.get('symbol') or h.get('document_id') or 'CASH'
        aa={key(h):h for h in previous['holdings']};bb={key(h):h for h in row['holdings']}
        pairs.append({'before_policy':previous['name'],'after_policy':row['name'],'holdings':[{'label':(bb.get(k) or aa[k])['label'],'before_pct':aa.get(k,{}).get('weight',0),'after_pct':bb.get(k,{}).get('weight',0),'change_pp':bb.get(k,{}).get('weight',0)-aa.get(k,{}).get('weight',0)} for k in sorted(set(aa)|set(bb))]})
    same_snapshot=bool(a.get('history_fingerprint') and a.get('history_fingerprint')==b.get('history_fingerprint'))
    messages=[f"Earlier saved run {before['run_id']} ({before['status']}) -> current saved run {after['run_id']} ({after['status']}).",f"Risk policy: {old.get('risk_preference')} -> {new.get('risk_preference')}."]
    for pair in pairs:
        messages.append(pair['before_policy']+' -> '+pair['after_policy']+': '+ '; '.join(f"{h['label']} {h['before_pct']:.2f}% -> {h['after_pct']:.2f}% ({h['change_pp']:+.2f} percentage points)" for h in pair['holdings']))
    if not pairs:messages.append('Both runs need feasible saved allocation outputs before a numerical comparison is available.')
    messages.append('Recorded cash targets and issuer caps explain policy changes; this comparison does not prove future performance or investment suitability.')
    if a.get('history_fingerprint') or b.get('history_fingerprint'):messages.append('Historical-price snapshots match.' if same_snapshot else 'Historical-price snapshots differ; changes cannot be attributed solely to the risk preference.')
    return {'before_run_id':before['run_id'],'after_run_id':after['run_id'],'changes':changes,'allocations':pairs,'same_history_snapshot':same_snapshot,'message':'\n\n'.join(messages)}


def assert_parent_scope(request,parent_request):
    if request.get('scope_mode')=='CURRENT' and (parent_request.get('source_mode')=='indian_market' or set(parent_request.get('document_ids',[]))!={request.get('selected_document_id')}):
        raise ValueError('Selected Only excludes sources in the previous strategy.')
