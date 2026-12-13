"""Real StateGraph + SQL checkpoints/tools; model decisions are deterministic fixtures here."""
import copy
import pytest
from sqlalchemy import create_engine,select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from app.db.base import Base
from app.db.models import DocumentRecord,DocumentMetric,DocumentChunk,DocumentRisk,Conversation,Message
from app.investment import tools,checkpointer,service,agents,graph
from app.investment.models import BoardRun,BoardEvent,BoardToolCall,BoardCheckpoint
from app.investment.schemas import BoardRequest,Plan,Decision
from app.investment.graph import build_graph
from app.domain.financial.portfolio import optimize

@pytest.fixture
def board_db(monkeypatch,tmp_path):
    engine=create_engine('sqlite:///'+str(tmp_path/'board.sqlite3'),connect_args={'check_same_thread':False})
    Base.metadata.create_all(engine,tables=[m.__table__ for m in (DocumentRecord,DocumentMetric,DocumentChunk,DocumentRisk,Conversation,Message,BoardRun,BoardEvent,BoardToolCall,BoardCheckpoint)])
    sessions=sessionmaker(bind=engine,expire_on_commit=False)
    for m in (tools,checkpointer,service,graph): monkeypatch.setattr(m,'SessionLocal',sessions)
    with sessions() as db:
        for uid,owner in [('A','alice'),('B','alice'),('C','bob')]:
            db.add(DocumentRecord(document_uid=uid,owner_sub=owner,filename=uid+'.pdf',stored_path='fixture',company_name=uid,file_type='pdf'))
            for metric,value in [('Total Revenue',200),('EBIT',20),('Net Income',10),('Free Cash Flow',15)]:
                for year in (2024,2025):
                    db.add(DocumentMetric(document_uid=uid,company_name=uid,metric_name=metric,fiscal_year=year,raw_value=value,unit='EUR',source_page=2,metadata_json={'scope':'consolidated'}))
            db.add(DocumentRisk(document_uid=uid,risk_title='Demand uncertainty',severity='Medium',source_page=3,excerpt='Demand may weaken.'))
            db.add(DocumentChunk(chunk_uid='chunk'+uid,document_uid=uid,chunk_text='Market outlook: demand uncertainty.',company_name=uid,page_number=3,source_filename=uid+'.pdf'))
        db.commit()
    def model(instruction,data,schema):
        if schema is Plan:
            return Plan(tasks=[{'agent':a,'purpose':'Review supplied evidence','dependencies':deps} for a,deps in [('fundamental',[]),('market',[]),('risk',['fundamental','market']),('portfolio',['fundamental','risk'])]])
        if schema is Decision:
            todo=data['required_remaining']
            return Decision(action='tool',tool=todo[0],reason='Need the actual authorized observation') if todo else Decision(action='finish',finding='Review documented profitability and demand risks alongside the stated evidence limitations.')
        if schema is agents.Synthesis: return agents.Synthesis(recommendation='Compare reported profitability with demand risks; valuation evidence remains unavailable, so no unconditional investment ranking is supported.',evidence_document_ids=['A','B'])
        return agents.Reflection(approved=True,assessment='Qualifying limitations retained; findings reference tool evidence.')
    monkeypatch.setattr(agents,'model_json',model)
    yield sessions
    engine.dispose()

def seed(sessions,scenario='none',holdings=True):
    request=BoardRequest(objective='Compare A and B long-term investments',document_ids=['A','B'],qa_scenario=scenario,
        holdings=[{'document_id':'A','label':'A','weight':60},{'document_id':'B','label':'B','weight':30},{'label':'Cash','weight':10}] if holdings else []).model_dump()
    with sessions() as db:
        db.add(BoardRun(run_id='run',owner_sub='alice',request_json=request,state_json={},status='running'));db.commit()
    return request

def drive(request,limit=100):
    cfg={'configurable':{'thread_id':'run'}}
    graph=build_graph('alice','run',request)
    seed={'run_id':'run','request':request}
    for _ in range(limit):
        graph.invoke(seed,cfg);seed=None
        state=graph.get_state(cfg)
        if not state.next:return state.values
    raise AssertionError('Graph failed to terminate within test budget')

def test_real_graph_tools_dependencies_and_optimization(board_db):
    request=seed(board_db);state=drive(request)
    assert state['status']=='limited' # External providers excluded truthfully.
    assert all(t['status']=='validated' for t in state['tasks'].values())
    assert set(state['findings']['risk']['observations']['validated_findings']['consumed_task_ids'])=={'fundamental','market'}
    assert set(state['findings']['portfolio']['observations']['validated_findings']['consumed_task_ids'])=={'fundamental','market','risk'}
    assert len(state['draft']['allocation']['scenarios'])==3
    with board_db() as db:
        assert len(list(db.scalars(select(BoardCheckpoint))))>=20
        assert len(list(db.scalars(select(BoardToolCall))))==9

def test_controlled_conflict_is_corrected_without_modifying_source(board_db):
    request=seed(board_db,'conflict_once');state=drive(request)
    assert state['corrections']==1 and state['tasks']['fundamental']['attempts']==2
    assert state['status']=='limited'
    with board_db() as db: assert db.scalar(select(DocumentMetric.raw_value).where(DocumentMetric.metric_name=='Total Revenue'))==200

def test_persistent_conflict_exhausts_bound_and_requires_review(board_db):
    state=drive(seed(board_db,'persistent_conflict'))
    assert state['status']=='needs_review' and state['corrections']==2
    assert state['tasks']['fundamental']['attempts']==3
    assert not state.get('draft')

def test_resume_new_graph_instance_skips_completed_fundamental_tools(board_db):
    request=seed(board_db);cfg={'configurable':{'thread_id':'run'}}
    graph=build_graph('alice','run',request);initial={'run_id':'run','request':request}
    for _ in range(8):
        graph.invoke(initial,cfg);initial=None
        state=graph.get_state(cfg)
        if state.values.get('tasks',{}).get('fundamental',{}).get('status')=='validated':break
    del graph
    restored=build_graph('alice','run',request)
    for _ in range(50):
        restored.invoke(None,cfg);state=restored.get_state(cfg)
        if not state.next:break
    assert state.values['status']=='limited'
    with board_db() as db:
        calls=list(db.scalars(select(BoardToolCall).where(BoardToolCall.tool=='report_metrics')))
        assert len(calls)==1

def test_owner_boundary_protects_runs_checkpoints_and_sources(board_db):
    request=seed(board_db)
    with pytest.raises(PermissionError):service.detail('bob','run')
    with pytest.raises(PermissionError):checkpointer.OwnedCheckpointSaver('bob','run').get_tuple({'configurable':{'thread_id':'run'}})
    with pytest.raises(PermissionError):checkpointer.OwnedCheckpointSaver('alice','run').get_tuple({'configurable':{'thread_id':'other'}})
    with board_db() as db:
        with pytest.raises(PermissionError):tools.authorize_documents(db,'alice',['C'])
    with pytest.raises(PermissionError):tools.BoardTools('alice','run',{**request,'document_ids':['C']}).execute('fundamental','report_metrics',{'current':'fundamental'})

@pytest.mark.parametrize('bad',[{'scope_mode':'CURRENT','selected_document_id':'A'}, {'holdings':[{'document_id':'A','label':'A','weight':60}]}, {'holdings':[{'document_id':'C','label':'C','weight':100}]}])
def test_request_rejects_scope_or_holdings_violations(bad):
    with pytest.raises(ValueError):BoardRequest(objective='Evaluate investments',document_ids=['A','B'],**bad)

def test_selected_only_never_calls_market_provider(board_db,monkeypatch):
    request=seed(board_db);request.update(scope_mode='CURRENT',allow_market=True,document_ids=['A'])
    result=tools.BoardTools('alice','run',request)._invoke('market_context',{'query':'Germany GDP growth'}, {})
    assert not result['available'] and 'policy' in result['limitations'][0]

def test_missing_holdings_are_not_invented(board_db):
    state=drive(seed(board_db,holdings=False))
    assert state['status']=='limited' and not state['draft']['allocation']['available']

def test_optimization_constraints_and_measured_improvement():
    results=optimize([{'document_id':'A','label':'A','weight':60},{'document_id':'B','label':'B','weight':30},{'document_id':None,'label':'Cash','weight':10}])
    for s in results['scenarios']:
        assert s['feasible'] and sum(h['weight'] for h in s['holdings'])==pytest.approx(100)
        assert s['after']['issuer_hhi']<s['before']['issuer_hhi']
        assert max(h['weight'] for h in s['holdings'] if h['document_id'])<=s['policy']['issuer_cap']+1e-6
    assert not optimize([{'document_id':'A','label':'A','weight':100}])['scenarios'][0]['feasible']

def test_api_owner_isolation_and_revoked_source(board_db,monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from app.investment import routes
    from app.services.auth_service import CurrentUser,get_current_user
    monkeypatch.setattr(routes,'SessionLocal',board_db)
    seed(board_db)
    app=FastAPI();app.include_router(routes.router)
    app.dependency_overrides[get_current_user]=lambda:CurrentUser(sub='bob',username='Bob',email=None,role='Analyst')
    with TestClient(app) as client:
        assert client.get('/api/board/runs').json()==[]
        for path,method in [('/api/board/runs/run','get'),('/api/board/runs/run/save','post'),('/api/board/runs/run/resume','post'),('/api/board/runs/run','delete')]:
            assert getattr(client,method)(path).status_code==404
        app.dependency_overrides[get_current_user]=lambda:CurrentUser(sub='alice',username='Alice',email=None,role='Analyst')
        assert client.get('/api/board/runs/run').status_code==200
        with board_db() as db:
            row=db.scalar(select(DocumentRecord).where(DocumentRecord.document_uid=='A'));row.owner_sub='bob';db.commit()
        assert client.get('/api/board/runs/run').status_code==404
        assert client.get('/api/board/runs').json()==[]

def test_pending_writes_before_parent_checkpoint_are_preserved(board_db):
    from langgraph.checkpoint.base import empty_checkpoint
    seed(board_db);saver=checkpointer.OwnedCheckpointSaver('alice','run')
    cp=empty_checkpoint();cfg={'configurable':{'thread_id':'run','checkpoint_id':cp['id']}}
    saver.put_writes(cfg,[('result',{'value':42})],'task')
    assert saver.get_tuple(cfg) is None
    saver.put({'configurable':{'thread_id':'run'}},cp,{'source':'loop','step':0},{})
    result=saver.get_tuple(cfg)
    assert result.pending_writes==[('task','result',{'value':42})]

def test_coordinator_interrupt_resume_reuses_validated_work(board_db):
    request=seed(board_db,'interrupt_once')
    with board_db() as db:
        row=db.get(BoardRun,'run');row.lease='lease-one';db.commit()
    service.execute('alice','run','lease-one')
    with board_db() as db:
        row=db.get(BoardRun,'run')
        assert row.status=='paused' and row.state_json['qa_interrupted']
        assert row.state_json['tasks']['fundamental']['status']=='validated'
        row.lease='lease-two';row.status='running';db.commit()
    service.execute('alice','run','lease-two')
    with board_db() as db:
        row=db.get(BoardRun,'run');assert row.status=='limited'
        assert len(list(db.scalars(select(BoardToolCall).where(BoardToolCall.tool=='report_metrics'))))==1

def test_specialist_repairs_numeric_prose_within_budget(board_db,monkeypatch):
    request=seed(board_db);original=agents.model_json;rejected=[False]
    def with_bad_once(instruction,data,schema):
        if schema is Decision and not data['required_remaining'] and not rejected[0]:
            rejected[0]=True;return Decision(action='finish',finding='Unsupported profit estimate 999%')
        return original(instruction,data,schema)
    monkeypatch.setattr(agents,'model_json',with_bad_once)
    state=drive(request);assert state['status']=='limited'
    with board_db() as db:
        assert any(e.detail.get('validation')=='decision_rejected' for e in db.scalars(select(BoardEvent)))

def test_provider_outage_retry_and_restore_preserve_completed_fundamentals(board_db,monkeypatch):
    request=seed(board_db,'provider_outage');request.update(allow_market=True,market_query='Germany GDP growth')
    with board_db() as db:
        row=db.get(BoardRun,'run');row.request_json=request;row.lease='lease-one';db.commit()
    service.execute('alice','run','lease-one')
    with board_db() as db:
        assert db.get(BoardRun,'run').status=='limited'
        assert sum(e.detail.get('retry',0) for e in db.scalars(select(BoardEvent)))==1
    from app.services.mcp_service import financial_mcp
    async def fixture_query(query):return {'evidence':[{'metric':'GDP growth','raw_value':1.,'period':'fixture','source':'fixture-only'}]}
    monkeypatch.setattr(financial_mcp,'query',fixture_query)
    monkeypatch.setattr(service,'qa_enabled',lambda:True)
    class ImmediateWorker:
        def submit(self,fn,*args):return fn(*args)
    monkeypatch.setattr(service,'workers',ImmediateWorker())
    service.recover_qa_provider('alice','run')
    with board_db() as db:
        assert db.get(BoardRun,'run').status in ('completed','limited'), [(e.node,e.detail) for e in db.scalars(select(BoardEvent).where(BoardEvent.node=='coordinator'))]
        assert len(list(db.scalars(select(BoardToolCall).where(BoardToolCall.tool=='report_metrics'))))==1
        assert any(t.observation.get('provider_result',{}).get('evidence') for t in db.scalars(select(BoardToolCall).where(BoardToolCall.tool=='market_context')))

def test_incomplete_page_provenance_is_excluded_without_editing_metrics(board_db):
    request=seed(board_db)
    with board_db() as db:
        row=db.scalar(select(DocumentMetric).where(DocumentMetric.document_uid=='A',DocumentMetric.metric_name=='EBIT',DocumentMetric.fiscal_year==2025));row.source_page=None;db.commit()
    adapter=tools.BoardTools('alice','run',request)
    with board_db() as db:
        source_before=db.scalar(select(DocumentMetric.raw_value).where(DocumentMetric.document_uid=='A',DocumentMetric.metric_name=='EBIT',DocumentMetric.fiscal_year==2025))
    for name in ('report_metrics','financial_ratios'):
        result=adapter._invoke(name,{},{});assert result['available']
        assert all(e.get('page') for r in result['records'] for e in r['evidence'])
        assert any('excluded' in text for text in result['limitations'])
    with board_db() as db:
        assert db.scalar(select(DocumentMetric.raw_value).where(DocumentMetric.document_uid=='A',DocumentMetric.metric_name=='EBIT',DocumentMetric.fiscal_year==2025))==source_before

def test_model_json_repairs_schema_once_without_live_provider(monkeypatch):
    import types
    from unittest.mock import Mock
    replies=[{'action':'finish','finding':{'invalid':'object'}},{'action':'finish','finding':'Qualified evidence-based assessment.'}]
    def response(**kwargs):
        import json
        return types.SimpleNamespace(choices=[types.SimpleNamespace(message=types.SimpleNamespace(content=json.dumps(replies.pop(0))))],usage=None)
    client=Mock();client.with_options.return_value=client;client.chat.completions.create.side_effect=response
    monkeypatch.setattr(agents,'_completion',lambda **kwargs:client.chat.completions.create(**kwargs))
    result=agents.model_json('Fixture contract check',{},Decision)
    assert result.finding=='Qualified evidence-based assessment.' and client.chat.completions.create.call_count==2

def test_controlled_decision_fixture_is_explicit_and_uses_real_tools(board_db,monkeypatch):
    request=seed(board_db);request['qa_reasoning_fixture']=True
    monkeypatch.undo()
    # Restore only the isolated persistence bindings; do not mock the fixture decision implementation.
    for m in (tools,checkpointer,service,graph):monkeypatch.setattr(m,'SessionLocal',board_db)
    with board_db() as db:db.get(BoardRun,'run').request_json=request;db.commit()
    state=drive(request)
    assert state['status']=='limited' and all(f['validated'] for f in state['findings'].values())
    assert 'fixture' in state['draft']['recommendation'].lower()
    with board_db() as db:assert len(list(db.scalars(select(BoardToolCall))))==9

def test_context_reuse_requires_explicit_model_intent_and_owned_run(board_db,monkeypatch):
    from app.investment.schemas import IntentResult
    prior={'document_ids':['A','B'],'holdings':[{'document_id':'A','label':'A','weight':60},{'document_id':'B','label':'B','weight':30},{'document_id':None,'label':'Cash','weight':10}]}
    monkeypatch.setattr(agents,'model_json',lambda *args:IntentResult(investment=True,confidence=.95,use_previous=True))
    result=agents.classify('Make this portfolio more conservative',[{'document_id':'A','company':'A'},{'document_id':'B','company':'B'}],prior)
    assert result.document_ids==['A','B'] and [h.weight for h in result.holdings]==[60,30,10]
    assert not result.clarification
    monkeypatch.setattr(service,'qa_enabled',lambda:False)
    with pytest.raises(ValueError,match='disabled'):
        service.create('alice',BoardRequest(objective='QA investment evaluation',document_ids=['A'],qa_reasoning_fixture=True))

def test_ratio_rejects_different_segments(board_db):
    from app.domain.financial.resolver import resolve_ratio,MetricResolutionError
    with board_db() as db:
        row=db.scalar(select(DocumentMetric).where(DocumentMetric.document_uid=='A',DocumentMetric.metric_name=='EBIT',DocumentMetric.fiscal_year==2025))
        row.metadata_json={'scope':'consolidated','segment':'Cars'};db.commit()
        with pytest.raises(MetricResolutionError):resolve_ratio(db,'A','ebit','revenue')

def test_model_context_retains_validated_risk_without_recursive_duplicates():
    upstream={'fundamental':{'summary':'Governed facts','validated':True,'observations':{'report_metrics':{'available':True,'records':[{'value':200}]}}}}
    risk={'summary':'Demand and concentration risk','validated':True,'observations':{'validated_findings':{'findings':upstream},'portfolio_exposure':{'available':True,'exposure':{'issuer_hhi':.45}}}}
    packed=agents.compact({'findings':{**upstream,'risk':risk}})
    assert packed['findings']['risk']['summary']=='Demand and concentration risk'
    assert packed['findings']['risk']['observations']['portfolio_exposure']['exposure']['issuer_hhi']==.45
    assert 'validated_findings' not in packed['findings']['risk']['observations']

def test_async_model_wallclock_timeout_cancels_request(monkeypatch):
    import asyncio,types,time
    cancelled=[]
    async def slow_create(**kwargs):
        try:await asyncio.sleep(2)
        except asyncio.CancelledError:cancelled.append(True);raise
    class Client:
        async def __aenter__(self):return types.SimpleNamespace(chat=types.SimpleNamespace(completions=types.SimpleNamespace(create=slow_create)))
        async def __aexit__(self,*args):return False
    monkeypatch.setattr(agents,'sdk_client',lambda **kwargs:Client())
    start=time.monotonic()
    with pytest.raises(TimeoutError):asyncio.run(agents._async_completion(kwargs={},messages=[],timeout=.02))
    assert cancelled and time.monotonic()-start<1

def test_usage_sessions_survive_failure_before_next_node_commit(board_db,monkeypatch):
    import types
    request=seed(board_db)
    with board_db() as db:
        row=db.get(BoardRun,'run');row.lease='usage-lease';row.state_json={'usage':{'llm_calls':3,'total_tokens':300},'usage_sessions':[]};db.commit()
    class FailingGraph:
        def get_state(self,config):return types.SimpleNamespace(values={'request':request})
        def invoke(self,*args,**kwargs):raise RuntimeError('controlled precommit failure')
    monkeypatch.setattr(service,'build_graph',lambda *args:FailingGraph())
    monkeypatch.setattr(service.llm_service,'usage_snapshot',lambda:{'llm_calls':2,'total_tokens':200})
    service.execute('alice','run','usage-lease')
    with board_db() as db:
        state=db.get(BoardRun,'run').state_json
        assert state['usage_sessions']==[{'llm_calls':3,'total_tokens':300}]
        assert state['usage']['llm_calls']==2

def test_critic_feedback_reaches_target_and_invalidates_dependents(board_db,monkeypatch):
    request=seed(board_db);original=agents.model_json;reviewed=[False];feedback_seen=[]
    def critique_once(instruction,data,schema):
        if schema is agents.Reflection and not reviewed[0]:
            reviewed[0]=True
            return agents.Reflection(approved=False,correction_agent='risk',issues=['Qualify the concentration interpretation; no volatility estimate is evidenced.'],assessment='Target Risk and dependent allocation commentary.')
        if schema is Decision and data['agent']=='risk' and data.get('correction_feedback'):feedback_seen.extend(data['correction_feedback'])
        return original(instruction,data,schema)
    monkeypatch.setattr(agents,'model_json',critique_once)
    state=drive(request)
    assert state['status']=='limited' and state['critique']['approved'] and state['corrections']==1
    assert feedback_seen and state['tasks']['risk']['attempts']==2 and state['tasks']['portfolio']['attempts']==2
    assert state['tasks']['fundamental']['attempts']==1 and state['tasks']['market']['attempts']==1

def test_persistent_critic_rejection_cannot_finalize(board_db,monkeypatch):
    request=seed(board_db);original=agents.model_json
    def reject(instruction,data,schema):
        if schema is agents.Reflection:return agents.Reflection(approved=False,correction_agent='risk',issues=['Unsupported narrative claim remains unresolved.'],assessment='Qualified review required.')
        return original(instruction,data,schema)
    monkeypatch.setattr(agents,'model_json',reject)
    state=drive(request)
    assert state['status']=='needs_review' and state['corrections']==1 and not state['critique']['approved']
    assert state['tasks']['risk']['attempts']==2 and state['tasks']['portfolio']['attempts']==2
    assert any('Evidence did not change' in issue for issue in state['issues'])
    with board_db() as db:
        assert not any(e.node=='finalize' for e in db.scalars(select(BoardEvent)))
