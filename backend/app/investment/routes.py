import asyncio
import json
import re
import time
from datetime import datetime,timezone
from fastapi import APIRouter, Depends, HTTPException, Request, Body
from fastapi.responses import StreamingResponse
from sqlalchemy import select, delete
from sqlalchemy.orm import defer
from app.db.session import SessionLocal
from app.db.models import DocumentRecord, Conversation, Message
from app.services.auth_service import CurrentUser, get_current_user, has_permission
from .schemas import BoardRequest, IntentRequest, IntentResult, MarketPreferences, DiscoveryRequest
from .models import BoardRun, BoardEvent, BoardToolCall, BoardCheckpoint
from .tools import owned_run, authorize_documents
from . import service, agents
from .request_binding import RequestClarification

router=APIRouter(prefix='/api/board',tags=['Investment Board'])

def api_error(exc):
    if isinstance(exc,HTTPException):return exc
    if isinstance(exc,PermissionError): return HTTPException(404,'Investment resource not found')
    if isinstance(exc,ValueError): return HTTPException(422,str(exc)[:400])
    return HTTPException(503,'Investment model service unavailable; existing financial workflows remain available')

@router.get('/capabilities')
def capabilities(user:CurrentUser=Depends(get_current_user)):
    from app.agents import registry
    from app.skills import governed
    from app.core.settings import settings
    return {'qa_enabled':service.qa_enabled(),'agents':['manager','market','fundamental','risk','portfolio','critic'],'persistence':'SQLAlchemy durable LangGraph checkpoints','trading':False,
            'engine':'v2' if settings.board_v2 else 'v1','agent_registry':registry.catalog(),'skills':governed.catalog()}

@router.get('/provider-status')
def provider_status(user:CurrentUser=Depends(get_current_user)):
    """Safe, quota-free diagnosis of configured Indian-market history provider."""
    from app.data.market_data import provider_status as status
    return status()

@router.get('/us-fundamentals/{ticker}')
def us_fundamentals(ticker: str, user: CurrentUser = Depends(get_current_user)):
    """Permitted internal research only; never treats US issuer metrics as NSE evidence."""
    from app.data.sec_edgar import company_statements as official_statements
    from .simfin_data import company_statements as vendor_statements
    try:
        # Prefer primary SEC issuer filings; SimFin is only a licensed or
        # internal-research fallback, never an equivalent official citation.
        official = official_statements(ticker)
        if official.get('available'):
            return official
        secondary = vendor_statements(ticker)
        if secondary.get('available'):
            secondary['source_attempts'] = [
                {'source': 'SEC EDGAR', 'reason': official.get('reason', 'No supported facts')},
                {'source': 'SimFin', 'available': True}]
            return secondary
        return {**official, 'source_attempts': [
            {'source': 'SEC EDGAR', 'reason': official.get('reason', '')},
            {'source': 'SimFin', 'reason': secondary.get('reason', '')}]}
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc

@router.post('/intent')
def intent(request:IntentRequest,user:CurrentUser=Depends(get_current_user)):
    try:
        from app.services.guardrails import financial_guardrails
        security=financial_guardrails.check_security(request.query)
        if not security.allowed:
            return IntentResult(investment=False,confidence=1,response_message=financial_guardrails.blocked_answer(security.reason,request.query))
        from .request_binding import board_command
        command=board_command(request.query)
        target_id=request.previous_run_id
        dated=False
        if command=='status' and re.search(r'\byesterday\b',request.query,re.I):
            dated=True
            day,choices=service.saved_runs_yesterday(user.sub,request.time_zone,request.scope_mode,request.selected_document_id,has_permission(user,'docs:read_all'))
            if len(choices)!=1:
                return IntentResult(investment=True,confidence=1,action='status',clarification=(f'Choose a saved strategy matched to {day}. Older plans use their creation date because their save date was not recorded.' if choices else f'No accessible saved strategy was found for {day}. No other date was substituted.'),run_choices=choices)
            target_id=choices[0]['run_id']
        with SessionLocal() as db:
            docs=authorize_documents(db,user.sub,request.document_ids,has_permission(user,'docs:read_all'))
            inventory=[{'document_id':d.document_uid,'company':d.company_name} for d in docs]
            previous=None
            if target_id:
                prior=owned_run(db,user.sub,target_id)
                authorize_documents(db,user.sub,prior.request_json['document_ids'],has_permission(user,'docs:read_all'))
                previous={k:prior.request_json.get(k) for k in ('document_ids','holdings','objective','horizon','risk_preference','source_mode','market_preferences')}
        if command:
            result=IntentResult(investment=True,confidence=1,action=command,use_previous=bool(previous))
            if command=='deny':
                result.response_message='I can only show strategies and reports authorized for your account. Another user’s private data is unavailable.'
                return result
            if not previous:
                result.clarification='Open your saved strategy from Investment Board history first. No strategy was changed.'
                return result
            if request.scope_mode=='CURRENT' and (not request.selected_document_id or previous.get('source_mode')=='indian_market' or set(previous.get('document_ids',[]))-{request.selected_document_id}):
                result.clarification='Selected Only excludes sources in this saved strategy. Switch to Smart Context or select a strategy limited to the selected report.'
                return result
            result.run_id=target_id
            result.response_message=service.command_message(user.sub,target_id,command,has_permission(user,'docs:read_all'))
            if dated:result.response_message=f"Strategy matched to {day} by {choices[0]['date_basis']}.\n\n"+result.response_message
            return result
        result=agents.classify(request.query,inventory,previous)
        # Board v2's Mutual Fund & ETF analyst reads named schemes itself: a model clarification that is only about a
        # fund missing from the stock universe must not block a run that also names stocks (live 13 Nov: the
        # Portfolio check-up rebalance hand-off stopped on "Nippon India Small Cap Fund is not in the universe").
        if (result.investment and result.clarification and re.search(r'\b(?:fund|etf|scheme)s?\b',result.clarification,re.I)
                and getattr(result.market_preferences,'symbols',None)):
            from .extended import fund_names
            if fund_names(request.query):result.clarification=''
        # "I've uploaded this report, I want to invest ₹5 lakh" always runs Board v2 with the report as primary evidence
        # (proof run 6, 14 Nov: the classifier sometimes chose report-only mode, which ran the older engine with no memo).
        from .service import _REPORT_REF
        if result.investment and result.source_mode!='indian_market' and _REPORT_REF.search(request.query or ''):
            uid=request.selected_document_id or next(iter(request.document_ids or []),None)
            if uid:
                from app.data import nse_catalog
                from app.db.models import DocumentRecord as _Doc
                from .request_binding import explicit_inputs
                from .schemas import MarketPreferences
                with SessionLocal() as db:
                    doc=db.scalar(select(_Doc).where(_Doc.document_uid==uid,_Doc.owner_sub.in_((user.sub,'demo-public'))))
                entry=nse_catalog.resolve(doc.company_name) if doc and doc.company_name else None
                if entry and entry['asset_type']=='Stock':
                    _syms,changes,_amb=explicit_inputs(request.query)
                    try:
                        result.market_preferences=MarketPreferences(symbols=[entry['symbol']],report_documents={entry['symbol']:uid},
                            **{k:v for k,v in changes.items() if k in ('investment_amount','horizon_months')})
                        result.source_mode='indian_market';result.clarification='';result.document_ids=[]
                    except ValueError:
                        pass
        if result.investment and re.search(r'\bautomotive\b',request.query,re.I) and re.search(r'\b(?:industry|market information|market outlook)\b',request.query,re.I):
            result.allow_market=True;result.market_query='automotive industry'
        from .commodity import commodity_subject
        if request.scope_mode=='CURRENT' and result.investment and commodity_subject(request.query) and result.clarification.startswith('**'):
            # B-38: a commodity is never in the selected report; say so and keep the public commodity view.
            result.clarification=commodity_subject(request.query).title()+" is not in your selected report, so this view uses public market data instead.\n\n"+result.clarification
            return result
        if request.scope_mode=='CURRENT' and result.investment:
            if result.source_mode=='indian_market': result.clarification='Selected Only excludes external markets. Switch to Smart Context to review Indian-market preferences.'
            if set(result.document_ids)-{request.selected_document_id}:
                result.clarification='Selected Only excludes another named company. Switch to Smart Context or select a permitted report.'
            if not request.selected_document_id: result.clarification='Select a report first.'
        return result
    except RequestClarification as exc:
        return IntentResult(investment=True, confidence=1, clarification=str(exc), source_mode='indian_market')
    except Exception as exc: raise api_error(exc) from exc

@router.post('/evidence-check')
def evidence_check(request:BoardRequest,user:CurrentUser=Depends(get_current_user)):
    """Check financial coverage before starting. Missing evidence returns upload/price-only choices."""
    from .evidence import check_evidence
    try:
        with SessionLocal() as db:return check_evidence(db,user.sub,request,has_permission(user,'docs:read_all'))
    except Exception as exc:raise api_error(exc) from exc

@router.post('/runs')
def create(request:BoardRequest,user:CurrentUser=Depends(get_current_user)):
    try: return service.create(user.sub,request,has_permission(user,'docs:read_all'))
    except Exception as exc: raise api_error(exc) from exc

@router.get('/runs')
def history(user:CurrentUser=Depends(get_current_user)):
    with SessionLocal() as db:
        rows=list(db.scalars(select(BoardRun).options(defer(BoardRun.state_json)).where(BoardRun.owner_sub==user.sub).order_by(BoardRun.created_at.desc()).limit(50)))
        result=[]
        for row in rows:
            try: authorize_documents(db,user.sub,row.request_json['document_ids'],has_permission(user,'docs:read_all'))
            except PermissionError: continue
            result.append(service.serialize(row,include_state=False))
        return result

@router.get('/runs/{run_id}')
def detail(run_id:str,user:CurrentUser=Depends(get_current_user)):
    try: return service.detail(user.sub,run_id,has_permission(user,'docs:read_all'))
    except Exception as exc: raise api_error(exc) from exc

@router.post('/runs/{run_id}/{action}')
def action(run_id:str,action:str,user:CurrentUser=Depends(get_current_user)):
    try:
        with SessionLocal() as db:
            row=owned_run(db,user.sub,run_id)
            authorize_documents(db,user.sub,row.request_json['document_ids'],has_permission(user,'docs:read_all'))
            if action=='pause':
                if row.status not in ('queued','running'): raise ValueError('Only a queued or running strategy can be paused')
                row.pause_requested=True
            elif action=='stop':
                # Board v2 "Stop": end the run between waves; it is cancelled, not resumable.
                if row.status not in ('queued','running'): raise ValueError('Only a queued or running strategy can be stopped')
                row.pause_requested=True
                row.request_json={**row.request_json,'_stop_requested':True}
            elif action=='save':
                row.saved=True
                if not row.request_json.get('_saved_at'):row.request_json={**row.request_json,'_saved_at':datetime.now(timezone.utc).isoformat()}
            elif action=='recover-provider':
                if not service.qa_enabled() or row.request_json.get('qa_scenario')!='provider_outage': raise ValueError('Not an enabled controlled outage run')
            elif action=='resume':
                if row.status in ('running','queued') and row.heartbeat>=__import__('time').time()-90: raise ValueError('An execution worker is still active')
            else: raise ValueError('Unsupported run action')
            db.commit()
        if action=='resume': service.submit(user.sub,run_id)
        if action=='recover-provider': service.recover_qa_provider(user.sub,run_id)
        return service.detail(user.sub,run_id,has_permission(user,'docs:read_all'))
    except Exception as exc: raise api_error(exc) from exc

def _delete_rows(db,rows,owner):
    deleted=[]
    for row in rows:
        run_id=row.run_id
        conv=db.scalar(select(Conversation).where(Conversation.conversation_uid==row.request_json.get('conversation_id'),Conversation.user_sub==owner))
        if conv:
            for message in db.scalars(select(Message).where(Message.conversation_id==conv.id)):
                if (message.payload or {}).get('board_run')==run_id:
                    message.payload={'route':'CHAT','board_deleted':True}
                    message.content='Investment strategy deleted.'
        for model in (BoardEvent,BoardToolCall,BoardCheckpoint):db.execute(delete(model).where(model.run_id==run_id,model.owner_sub==owner))
        db.delete(row);deleted.append(run_id)
    return deleted


@router.delete('/runs')
def remove_inactive(confirm:bool=Body(...,embed=True),user:CurrentUser=Depends(get_current_user)):
    if confirm is not True:raise HTTPException(422,'Confirm deletion of inactive investment plans.')
    try:
        with SessionLocal() as db:
            # One transaction, owner-bound row locks; queued/leased workers are preserved.
            rows=list(db.scalars(select(BoardRun).where(BoardRun.owner_sub==user.sub,BoardRun.lease.is_(None),BoardRun.status.in_(['completed','limited','needs_review','failed','cancelled','paused'])).with_for_update()))
            deleted=_delete_rows(db,rows,user.sub);db.commit()
        return {'deleted':True,'deleted_ids':deleted,'count':len(deleted)}
    except Exception as exc:raise api_error(exc) from exc


@router.delete('/runs/{run_id}')
def remove(run_id:str,user:CurrentUser=Depends(get_current_user)):
    try:
        with SessionLocal() as db:
            row=db.scalar(select(BoardRun).where(BoardRun.run_id==run_id,BoardRun.owner_sub==user.sub).with_for_update())
            if row is None:raise PermissionError('Investment run not found')
            if row.lease or row.status in ('queued','running','correcting'):raise ValueError('Pause the strategy and wait for its checkpoint before deleting it')
            _delete_rows(db,[row],user.sub);db.commit()
        return {'deleted':True}
    except Exception as exc:raise api_error(exc) from exc


@router.get('/runs/{run_id}/events')
def events(run_id: str, request: Request, user: CurrentUser = Depends(get_current_user)):
    """Authenticated status stream. Reauthorize source access on every refresh."""
    read_all = has_permission(user, 'docs:read_all')
    try:
        initial = service.detail(user.sub, run_id, read_all)
    except Exception as exc:
        raise api_error(exc) from exc

    async def updates():
        snapshot = initial
        deadline = time.monotonic() + 30
        while time.monotonic() < deadline:
            if await request.is_disconnected():
                return
            payload = {'run_id': run_id, 'status': snapshot['status'],
                       'current': snapshot['state'].get('current'),
                       'checkpoint_count': snapshot['checkpoint_count'], 'event_count': len(snapshot['events'])}
            yield 'event: status\ndata: ' + json.dumps(payload) + '\n\n'
            if snapshot['status'] in service.TERMINAL or snapshot['status'] == 'paused':
                yield 'event: done\ndata: {}\n\n'
                return
            await asyncio.sleep(1)
            try:
                snapshot = await asyncio.to_thread(service.detail, user.sub, run_id, read_all)
            except Exception as exc:
                yield 'event: error\ndata: ' + json.dumps({'error_type': type(exc).__name__, 'message': 'Stream stopped; refresh or sign in again.'}) + '\n\n'
                return
        yield 'event: reconnect\ndata: {}\n\n'

    return StreamingResponse(updates(), media_type='text/event-stream',
        headers={'Cache-Control': 'no-cache', 'X-Accel-Buffering': 'no'})


@router.get('/universe')
def universe(user:CurrentUser=Depends(get_current_user)):
    from .universe import UNIVERSE, SECTORS, DEFAULT_SYMBOLS
    return {'market':'India','companies':list(UNIVERSE.values()),'sectors':SECTORS,'default_symbols':DEFAULT_SYMBOLS,
            'coverage':'Curated sector suggestions plus a dated official NSE EQ identity catalog. Quotes/history depend on provider coverage; listing exchange is recorded per company.'}


@router.post('/discover')
def discover(request:DiscoveryRequest,user:CurrentUser=Depends(get_current_user)):
    from .universe import discover as shortlist
    try:return shortlist(request.query,request.sectors,request.symbols)
    except Exception as exc:raise api_error(exc) from exc


@router.post('/market-preview')
def market_preview(preferences:MarketPreferences,user:CurrentUser=Depends(get_current_user)):
    """Deterministic provider/covariance/return preview; no LLM, no trade, no graph run."""
    from app.finance.market_analysis import allocations, history_observation
    try:
        values=preferences.model_dump()
        snapshot=history_observation(values)
        return {'source_mode':'indian_market','preferences':values,'fundamentals':fundamentals_preview(preferences,user),'market':snapshot,'allocation':allocations(values,'all',history_snapshot=snapshot)}
    except Exception as exc:raise api_error(exc) from exc


@router.get('/public-reports')
def public_reports(user:CurrentUser=Depends(get_current_user)):
    from .report_sources import catalog
    return {'reports':catalog(),'discovery':{'provider':'NSE annual-report index','symbol_based':True,'api_key_required':False,'scope':'supported readable annual consolidated profit-and-loss layouts'},'coverage':'Reviewed issuer readers plus automatic NSE filing discovery and shared statement extraction for other listed companies. Older-file fallback is dated explicitly. Missing, scanned, inaccessible or unsupported statements still offer upload or price-only research.'}


@router.post('/fundamentals-preview')
def fundamentals_preview(preferences:MarketPreferences,user:CurrentUser=Depends(get_current_user)):
    """Read page-backed fundamentals without a model, price request or graph run."""
    from .report_sources import uploaded_reports
    from app.finance.market_analysis import fundamentals_observation
    try:
        values=preferences.model_dump()
        with SessionLocal() as db:
            docs=authorize_documents(db,user.sub,list(values['report_documents'].values()),has_permission(user,'docs:read_all'))
            uploaded=uploaded_reports(db,values,docs)
        return fundamentals_observation(values,uploaded)
    except Exception as exc:raise api_error(exc) from exc


@router.get('/runs/{run_id}/memo.pdf')
def memo_pdf(run_id:str,user:CurrentUser=Depends(get_current_user)):
    """Board v2 memo as a PDF (the same memo the screen shows)."""
    from fastapi.responses import Response
    try:
        with SessionLocal() as db:
            row=owned_run(db,user.sub,run_id)
            authorize_documents(db,user.sub,row.request_json['document_ids'],has_permission(user,'docs:read_all'))
            memo=(row.state_json or {}).get('memo')
        if not memo:raise ValueError('This plan has no finished memo yet')
        from .v2.pdf import render
        return Response(render(memo),media_type='application/pdf',headers={'Content-Disposition':f'attachment; filename="FinDoc_Investment_Board_{run_id[:8]}.pdf"'})
    except Exception as exc: raise api_error(exc) from exc
