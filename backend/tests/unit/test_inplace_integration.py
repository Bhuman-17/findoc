"""In-place refactor, statement identity and durable SQL queue regressions."""
import importlib
import time
import pytest
import pandas as pd
import pymupdf
from sqlalchemy import create_engine,select
from sqlalchemy.orm import sessionmaker
from app.db.base import Base
from app.investment.models import BoardRun,BoardCheckpoint
from app.investment import service,worker,checkpointer,tools
from app.data import nse_filings,simfin_data,twelve_data

@pytest.mark.parametrize('legacy,canonical',[
 ('app.domain.financial.resolver','app.finance.resolver'),
 ('app.domain.financial.portfolio','app.finance.portfolio'),
 ('app.domain.financial.context','app.finance.context'),
 ('app.domain.financial.comparative','app.finance.comparative'),
 ('app.investment.market_analysis','app.finance.market_analysis'),
 ('app.investment.market_data','app.data.market_data'),
 ('app.investment.public_history','app.data.public_history'),
 ('app.investment.public_filings','app.data.nse_filings'),
 ('app.financial_data.twelve_data','app.data.twelve_data'),
 ('app.investment.twelve_data','app.data.twelve_data'),
])
def test_moved_modules_preserve_identity_and_patch_boundary(legacy,canonical):
    assert importlib.import_module(legacy) is importlib.import_module(canonical)

def _statement(title,labels,year_header='For the year ended 31 March'):
    doc=pymupdf.open();page=doc.new_page(width=600,height=800)
    for x,y,value in [(25,25,'HCL Technologies Limited'),(25,55,title),(25,75,'INR in crore'),
                      (25,95,year_header),(400,115,'2026'),(500,115,'2025')]:
        page.insert_text((x,y),value,fontsize=8)
    for i,(label,current,prior) in enumerate(labels):
        for x,value in [(25,label),(400,current),(500,prior)]:page.insert_text((x,150+i*25),value,fontsize=8)
    return doc

@pytest.mark.parametrize('section,title,labels,header,metric,value',[
 ('balance','Consolidated Balance Sheet',[('Total assets','1,234','1,100'),('Total equity','700','600')],'As at 31 March','total_assets','1234'),
 ('cashflow','Consolidated Statement of Cash Flows',[('Net cash from operating activities','123','(10)')],'For the year ended 31 March','operating_cash_flow','123'),
])
def test_statement_sections_keep_label_year_unit_and_sign(section,title,labels,header,metric,value):
    with _statement(title,labels,header) as doc:
        row=nse_filings.parse_region(doc[0],doc[0].rect,2026,section)
    assert row['metrics'][metric][0][1]==value
    if section=='cashflow':assert row['metrics'][metric][1][1]=='-10'


def test_final_net_profit_is_distinct_from_preassociate_after_tax_subtotal():
    with _statement('Consolidated Statement of Profit and Loss',[
        ('Revenue from operations','100','90'),('Profit after tax','20','19'),('Net profit for the year','25','23')]) as doc:
        row=nse_filings.parse_region(doc[0],doc[0].rect,2026)
    assert row['metrics']['net_income'][0][1]=='25'
    assert 'Net profit' in row['source_rows']['net_income']


def test_duplicate_same_definition_net_profit_still_rejected():
    with _statement('Consolidated Statement of Profit and Loss',[
        ('Revenue from operations','100','90'),('Profit for the year','20','19'),('Profit for the year','25','23')]) as doc:
        with pytest.raises(ValueError,match='Ambiguous duplicate'):nse_filings.parse_region(doc[0],doc[0].rect,2026)

@pytest.mark.parametrize('currency',[None,'INR','EUR'])
def test_simfin_never_assumes_usd_from_dataset_name(currency):
    row={'Ticker':'MSFT','Report Date':'2025-06-30','Revenue':10}
    if currency is not None:row['Currency']=currency
    with pytest.raises(ValueError):simfin_data._normalize_frame(pd.DataFrame([row]),'MSFT','income')

@pytest.fixture
def queue_db(tmp_path,monkeypatch):
    engine=create_engine('sqlite:///'+str(tmp_path/'queue.sqlite'))
    Base.metadata.create_all(engine,tables=[BoardRun.__table__,BoardCheckpoint.__table__])
    sessions=sessionmaker(bind=engine,expire_on_commit=False)
    for module in (worker,service,checkpointer,tools):monkeypatch.setattr(module,'SessionLocal',sessions)
    monkeypatch.setattr(service.settings,'board_execution_mode','external')
    monkeypatch.setattr(service.settings,'board_worker_namespace','test-current-workspace')
    yield sessions
    engine.dispose()

def _run(sessions,run='run',owner='alice',status='paused',namespace=None,lease=None,heartbeat=0):
    request={'document_ids':[]}
    if namespace:request.update(_execution_backend='external',_worker_namespace=namespace)
    with sessions() as db:
        db.add(BoardRun(run_id=run,owner_sub=owner,status=status,request_json=request,state_json={},lease=lease,heartbeat=heartbeat))
        db.commit()

def test_external_submit_commits_queue_without_starting_api_thread(queue_db,monkeypatch):
    _run(queue_db)
    monkeypatch.setattr(service.workers,'submit',lambda *a:pytest.fail('API must not launch an external job'))
    service.submit('alice','run')
    with queue_db() as db:
        row=db.get(BoardRun,'run')
        assert row.status=='queued' and row.lease is None
        assert row.request_json['_worker_namespace']=='test-current-workspace'
    claimed=worker.claim();assert claimed[:2]==('alice','run') and claimed[2]
    assert worker.claim() is None

def test_worker_never_claims_other_namespace_or_unmarked_existing_runs(queue_db):
    _run(queue_db,'old',status='queued')
    _run(queue_db,'other',status='queued',namespace='another-installation')
    assert worker.claim() is None

def test_stale_worker_claim_changes_lease_and_fences_old_checkpoint_and_tool(queue_db):
    _run(queue_db,status='running',namespace='test-current-workspace',lease='old',heartbeat=time.time()-91)
    claimed=worker.claim();assert claimed[2]!='old'
    with pytest.raises(PermissionError):checkpointer.OwnedCheckpointSaver('alice','run','old').get_tuple({'configurable':{'thread_id':'run'}})
    with queue_db() as db:
        with pytest.raises(PermissionError):tools.BoardTools('alice','run',{'document_ids':[]},execution_lease='old')._authorize_execution(db)

def test_pause_before_worker_claim_preserves_queue_progress(queue_db):
    _run(queue_db,status='queued',namespace='test-current-workspace')
    with queue_db() as db:row=db.get(BoardRun,'run');row.pause_requested=True;db.commit()
    assert worker.claim() is None
    with queue_db() as db:assert db.get(BoardRun,'run').status=='paused'

def test_external_resume_rejects_wrong_owner_and_live_lease(queue_db):
    _run(queue_db,status='running',namespace='test-current-workspace',lease='live',heartbeat=time.time())
    with pytest.raises(PermissionError):service.submit('bob','run')
    with pytest.raises(ValueError):service.submit('alice','run')


def test_simfin_bulk_downloads_require_confirmed_account_permission(monkeypatch):
    monkeypatch.setattr(simfin_data.settings,'simfin_enabled',True)
    monkeypatch.setattr(simfin_data.settings,'simfin_bulk_downloads_allowed',False)
    result=simfin_data.company_statements('MSFT')
    assert result['error_code']=='license_confirmation_required' and not result['records']


def test_parent_report_does_not_mix_explicit_subsidiary_statements(tmp_path):
    parent=_statement('Consolidated Statement of Profit and Loss',[('Revenue from operations','100','90'),('Profit for the year','20','19')])
    child=_statement('Consolidated Statement of Profit and Loss',[('Revenue from operations','9','8'),('Profit for the year','2','1')])
    # Place a distinct legal issuer before the title; opening content alone is insufficient.
    for rect in child[0].search_for('HCL Technologies Limited'):child[0].add_redact_annot(rect)
    child[0].apply_redactions()
    child[0].insert_text((25,25),'Different Subsidiary Limited',fontsize=8)
    parent.insert_pdf(child);child.close();path=tmp_path/'parent.pdf';parent.save(path);parent.close()
    rows=nse_filings.parse_pdf(path,2026,issuer='hcl technologies')
    assert len(rows)==1 and rows[0]['page']==1


def test_compact_fiscal_year_columns_keep_annual_end_year_binding():
    with _statement('Consolidated Statement of Profit and Loss',[('Revenue from operations','100','90'),('Profit for the year','20','19')]) as doc:
        page=doc[0]
        for rect in page.search_for('2026')+page.search_for('2025'):page.add_redact_annot(rect)
        page.apply_redactions()
        page.insert_text((400,115),'2025-26',fontsize=8);page.insert_text((500,115),'2024-25',fontsize=8)
        result=nse_filings.parse_region(page,page.rect,2026)
    assert result['metrics']['revenue'][0][:2]==(2026,'100')


def test_balance_sheet_title_date_cannot_override_actual_year_columns():
    with _statement('Consolidated balance sheet as at March 31, 2026',[('Total assets','1,234','1,100')],'As at 31 March') as doc:
        row=nse_filings.parse_region(doc[0],doc[0].rect,2026,'balance')
    assert row['metrics']['total_assets'][0][:2]==(2026,'1234')


def test_unit_caption_below_year_headings_preserves_column_binding():
    with _statement('Consolidated Statement of Profit and Loss',[('Revenue from operations','100','90'),('Profit for the year','20','19')]) as doc:
        page=doc[0]
        for rect in page.search_for('INR in crore'):page.add_redact_annot(rect)
        page.apply_redactions();page.insert_text((25,130),'INR in crore',fontsize=8)
        result=nse_filings.parse_region(page,page.rect,2026)
    assert result['metrics']['revenue'][0][:2]==(2026,'100')


def test_manager_rewrite_receives_actual_critic_feedback_without_modifying_observations(monkeypatch):
    from app.investment import manager,agents
    observed={}
    def model(prompt,data,schema):
        observed.update(data)
        return agents.Synthesis(recommendation='A conditional research result that retains the actual evidence limitations.',evidence_document_ids=['A'])
    monkeypatch.setattr(agents,'model_json',model)
    findings={}
    state={'request':{'objective':'Review the portfolio','source_mode':'reports','document_ids':['A'],'horizon':'long-term'},'findings':findings,'issues':['Remove an unsupported guarantee.'],'critique':{'approved':False,'assessment':'A guarantee was unsupported.'}}
    manager.synthesize(state)
    assert observed['correction_feedback']['issues']==state['issues']
    assert observed['correction_feedback']['critic']==state['critique']
    assert state['findings'] is findings and findings=={}


def test_source_upload_selection_keeps_provider_code_and_excludes_credentials_and_user_reports():
    import importlib.util
    from pathlib import Path
    root=Path(__file__).resolve().parents[3]
    spec=importlib.util.spec_from_file_location('findoc_upload_builder',root/'scripts/delivery/build_chat_uploads.py')
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    selected={p.relative_to(root).as_posix() for p in module.select_files()}
    assert 'backend/app/data/twelve_data.py' in selected and 'backend/app/data/simfin_data.py' in selected
    assert '.env' not in selected and 'frontend/.env' not in selected
    assert {p for p in selected if p.startswith('data/')}=={'data/reports/TechVision_Annual_Report_2024.pdf'}
    assert not any('/uploads/' in p or '/.findoc/' in p for p in selected)
    assert not any(p.startswith(('docs/archive/','docs/qa/evidence/','docs/capstone/','specs/','.specify/')) for p in selected)
    assert {'docs/02_Architecture.md','docs/16_LangGraph_Guide.md','docs/13_Demo_Script.md','docs/README.md'}<=selected
    assert not module.OUTPUT.resolve().is_relative_to(root.resolve())


def test_locked_mcp_sdk_registers_the_existing_financial_protocol_tools():
    import asyncio,importlib.util
    from pathlib import Path
    root=Path(__file__).resolve().parents[3]
    spec=importlib.util.spec_from_file_location('findoc_protocol_smoke',root/'mcp-server/mcp_stdio.py')
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    registered=asyncio.run(module.mcp.list_tools())
    assert {'get_fx_rate','get_market_quote','get_company_overview','get_sec_company_facts'}<={t.name for t in registered}


def test_mcp_provider_errors_never_expose_key_bearing_urls_or_provider_messages(monkeypatch):
    import asyncio,importlib.util,httpx
    from pathlib import Path
    from fastapi import HTTPException
    root=Path(__file__).resolve().parents[3]
    secret='test-only-key-not-a-real-credential'
    class Client:
        def __init__(self,**kwargs):pass
        async def __aenter__(self):return self
        async def __aexit__(self,*args):pass
        async def get(self,*args,**kwargs):
            request=httpx.Request('GET','https://provider.invalid/?apikey='+secret)
            response=httpx.Response(403,request=request,text=secret)
            raise httpx.HTTPStatusError('request '+str(request.url),request=request,response=response)
    monkeypatch.setenv('ALPHA_VANTAGE_API_KEY',secret)
    monkeypatch.setattr(httpx,'AsyncClient',Client)
    for name,file in [('gateway','server.py'),('protocol','mcp_stdio.py')]:
        spec=importlib.util.spec_from_file_location('sanitized_mcp_'+name,root/'mcp-server'/file)
        module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
        if name=='gateway':
            try:asyncio.run(module.company_overview('AAPL'))
            except HTTPException as exc:
                assert exc.status_code==503 and secret not in exc.detail and 'provider.invalid' not in exc.detail
            else:raise AssertionError('Expected a typed provider failure')
        else:
            result=asyncio.run(module.get_company_overview('AAPL'))
            assert result=={'error':'Financial provider unavailable','error_type':'HTTPStatusError'}


def test_uploaded_annual_cells_use_source_columns_and_final_profit_without_database_rewrite(tmp_path,monkeypatch):
    from types import SimpleNamespace
    from app.investment.report_sources import uploaded_statement_rows
    from app.investment.universe import UNIVERSE
    monkeypatch.setitem(UNIVERSE,'HCLTECH',{'name':'HCL Technologies Limited'})
    with _statement('Consolidated Statement of Profit and Loss',[
        ('Revenue from operations','100','90'),('Profit after tax','20','19'),('Profit for the year','25','23')]) as pdf:
        path=tmp_path/'readable.pdf';pdf.save(path)
    doc=SimpleNamespace(stored_path=str(path),fiscal_year=2026,company_name='HCL Technologies Limited',document_uid='public',filename=path.name)
    rows=uploaded_statement_rows(doc,'HCLTECH')
    assert rows and all(r['evidence'][0]['documentId']=='public' and r['evidence'][0]['page']==1 for r in rows)
    profit=next(r for r in rows if r['metricId']=='Net Profit including non-controlling interests' and r['period']=='FY2026')
    assert profit['value']==25 and profit['unit']=='INR crore'
    assert uploaded_statement_rows(doc,'JIOPLATFORMS')==[]


def test_setup_requires_active_guardrails_but_not_unused_optional_provider_sdks(monkeypatch,capsys):
    import importlib.util,sys
    from pathlib import Path
    root=Path(__file__).resolve().parents[3]
    spec=importlib.util.spec_from_file_location('findoc_setup_diagnostic',root/'scripts/diagnostics/check_environment.py')
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    monkeypatch.setattr(sys,'argv',['check_environment.py','--strict'])
    monkeypatch.setattr(module,'database_connection_ok',lambda:(True,'isolated fixture'))
    monkeypatch.setattr(module,'installed',lambda name:name not in {'guardrails','ragas','llama_index.tools.mcp'})
    assert module.guardrail_rules_ok() is True
    assert module.main()==0
    output=capsys.readouterr().out
    assert '[OK] FinDoc financial guardrail rules' in output
    assert '[OPTIONAL-NOT-CONFIGURED] Guardrails AI PII enhancement' in output
    monkeypatch.setattr(module,'guardrail_rules_ok',lambda:False)
    assert module.main()==2
