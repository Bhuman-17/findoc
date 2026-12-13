"""Typed, authorized Fin workspace actions with durable artifacts and idempotency."""
from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Literal
from pydantic import BaseModel, Field, model_validator
from fastapi import HTTPException
from sqlalchemy import select
from app.db.models import DocumentRecord, FinWorkspaceArtifact, Conversation
from app.db.session import SessionLocal
from app.finance.resolver import resolve_metric_series, build_chart, build_comparison, MetricResolutionError
from app.services.conversation_service import conversation_service

ActionType = Literal['create_chart', 'create_table', 'pin_dashboard_widget', 'unpin_dashboard_widget',
                     'rename_widget', 'delete_widget', 'set_chart_type', 'navigate_workspace']

class FinActionRequest(BaseModel):
    workspace: Literal['dashboard','assistant','research','compare','valuation','portfolio','board'] | None = None
    action_type: ActionType
    document_id: str | None = None
    document_ids: list[str] = Field(default_factory=list, max_length=8)
    scope_mode: Literal['CURRENT','AUTO','ALL','COMPARE'] = 'AUTO'
    selected_document_id: str | None = None
    metric_id: str = 'revenue'
    metric_ids: list[str] = Field(default_factory=list, max_length=8)
    years: list[int] = Field(default_factory=list, max_length=30)
    growth: bool = False
    chart_kind: Literal['line', 'bar'] = 'line'
    show_growth: bool = False
    period_count: int | None = Field(default=None, ge=2, le=20)
    artifact_id: str | None = None
    title: str | None = Field(default=None, max_length=200)
    conversation_id: str | None = None
    original_query: str | None = Field(default=None, max_length=3000)
    context_revision: int = Field(default=0, ge=0)
    idempotency_key: str | None = Field(default=None, max_length=100)

    @model_validator(mode='after')
    def check_required(self):
        if self.original_query:
            from app.services.guardrails import financial_guardrails
            security=financial_guardrails.check_security(self.original_query)
            if not security.allowed:raise ValueError(security.reason)
        if self.scope_mode=='CURRENT' and not self.selected_document_id and self.action_type!='navigate_workspace':
            raise ValueError('Selected Only requires an active report')
        if self.action_type=='navigate_workspace' and not self.workspace:
            raise ValueError('Choose a supported financial workspace.')
        if self.action_type in ('create_chart', 'create_table') and not self.document_id and not self.document_ids and not self.artifact_id:
            raise ValueError('A source document or existing artifact is required')
        if self.action_type in ('pin_dashboard_widget', 'unpin_dashboard_widget', 'rename_widget', 'delete_widget', 'set_chart_type') and not self.artifact_id:
            raise ValueError('Artifact ID is required')
        if self.years and any(y < 1900 or y > 2100 for y in self.years):
            raise ValueError('Fiscal year outside supported range')
        return self


def serialize(row: FinWorkspaceArtifact) -> dict:
    return {'artifactId': row.artifact_uid, 'kind': row.kind, 'title': row.title,
            'documentIds': row.document_ids_json, 'payload': row.payload_json,
            'pinned': bool(row.pinned), 'conversationId': row.conversation_uid,
            'createdAt': row.created_at.isoformat() if row.created_at else None,
            'updatedAt': row.updated_at.isoformat() if row.updated_at else None}


def list_artifacts(user_sub: str, *, read_all: bool = False, pinned: bool = False, conversation_id: str | None = None) -> list[dict]:
    with SessionLocal() as db:
        from app.services.storage_lifecycle import INTERNAL_KINDS
        stmt = select(FinWorkspaceArtifact).where(FinWorkspaceArtifact.owner_sub == user_sub, FinWorkspaceArtifact.kind.notin_(INTERNAL_KINDS))
        if pinned:
            stmt = stmt.where(FinWorkspaceArtifact.pinned.is_(True))
        if conversation_id:
            stmt = stmt.where(FinWorkspaceArtifact.conversation_uid == conversation_id)
        rows=list(db.scalars(stmt.order_by(FinWorkspaceArtifact.id.desc()).limit(100)).all())
        return [serialize(r) for r in rows if _sources_visible(db,r.document_ids_json,user_sub,read_all)]


def _sources_visible(db, document_ids, user_sub, read_all):
    if not document_ids:
        return False
    docs=list(db.scalars(select(DocumentRecord).where(DocumentRecord.document_uid.in_(document_ids))).all())
    return len(docs)==len(set(document_ids)) and all(read_all or doc.owner_sub in (user_sub,'demo-public') for doc in docs)


def _assert_selected_scope(ids, request):
    if request.scope_mode=='CURRENT' and set(ids)!={request.selected_document_id}:
        raise HTTPException(422,'Selected Only excludes this artifact source set. Select its report or change the source scope.')


def execute(request: FinActionRequest, user_sub: str, *, read_all: bool = False) -> dict:
    """All ownership and source validation is server-side, including updates/undo."""
    with SessionLocal() as db:
        if request.action_type=='navigate_workspace':
            conv=db.scalar(select(Conversation).where(Conversation.conversation_uid==request.conversation_id,Conversation.user_sub==user_sub))
            if conv is None:raise HTTPException(404,'Conversation not found')
            source_ids=[request.selected_document_id] if request.selected_document_id else []
            if source_ids and not _sources_visible(db,source_ids,user_sub,read_all):raise HTTPException(404,'Source report not found')
            audit={'action_type':'navigate_workspace','workspace':request.workspace,'scope_mode':request.scope_mode,
                'document_scope':source_ids,'source_restrictions_changed':False,'context_revision':request.context_revision}
            answer='Opening '+request.workspace.replace('_',' ')+' workspace. Your source restrictions are retained.'
            db.commit()  # Release the read transaction before existing history writes.
            conversation_service.add_message(request.conversation_id,'user',request.original_query or 'Open '+request.workspace)
            conversation_service.add_message(request.conversation_id,'assistant',answer,'CHAT',{'route':'CHAT','answer':answer,'audit':audit,'navigation':request.workspace})
            return {'navigation':request.workspace,'answer':answer,'audit':audit}
        if request.idempotency_key:
            prior = db.scalar(select(FinWorkspaceArtifact).where(
                FinWorkspaceArtifact.owner_sub == user_sub,
                FinWorkspaceArtifact.idempotency_key == request.idempotency_key))
            if prior:
                from app.services.storage_lifecycle import INTERNAL_KINDS
                if prior.kind in INTERNAL_KINDS:
                    raise HTTPException(404, 'Workspace artifact not found')
                if not _sources_visible(db,prior.document_ids_json,user_sub,read_all):
                    raise HTTPException(404,'Workspace artifact not found')
                _assert_selected_scope(prior.document_ids_json,request)
                return {'artifact':serialize(prior),'replayed':True,'answer':f'Restored saved artifact: {prior.title}.','audit':{'financial_context':(prior.payload_json or {}).get('financialContext')}}
        existing = None
        if request.artifact_id:
            existing = db.scalar(select(FinWorkspaceArtifact).where(
                FinWorkspaceArtifact.artifact_uid == request.artifact_id,
                FinWorkspaceArtifact.owner_sub == user_sub))
            from app.services.storage_lifecycle import INTERNAL_KINDS
            if not existing or existing.kind in INTERNAL_KINDS or not _sources_visible(db,existing.document_ids_json,user_sub,read_all):
                raise HTTPException(404, 'Workspace artifact not found')
            _assert_selected_scope(existing.document_ids_json,request)
        if request.conversation_id and not db.scalar(select(Conversation.id).where(
                Conversation.conversation_uid == request.conversation_id, Conversation.user_sub == user_sub)):
            raise HTTPException(404, 'Conversation not found')
        if request.action_type in ('create_chart', 'create_table'):
            doc_ids = list(dict.fromkeys(request.document_ids or ([request.document_id] if request.document_id else existing.document_ids_json if existing else [])))
            if request.document_id and request.document_id not in doc_ids:
                raise HTTPException(422, 'Source document fields disagree')
            docs = []
            for doc_uid in doc_ids:
                doc = db.scalar(select(DocumentRecord).where(DocumentRecord.document_uid == doc_uid))
                if doc is None or (not read_all and doc.owner_sub not in (user_sub, 'demo-public')):
                    raise HTTPException(404, 'Document not found')
                docs.append(doc)
            _assert_selected_scope(doc_ids,request)
            metrics=list(dict.fromkeys(request.metric_ids or [request.metric_id]))
            if len(metrics)>1 and (request.action_type=='create_chart' or request.growth or 'revenue_growth' in metrics):
                raise HTTPException(422,'Use one metric for a chart or growth calculation. Multi-metric reported tables retain each metric and unit separately.')
            try:
                if len(metrics)>1:
                    all_series=[]
                    for metric in metrics:
                        metric_series=[]
                        for doc in docs:
                            records=resolve_metric_series(db,doc.document_uid,metric,request.years)
                            if not records or (request.years and set(request.years)-{r['year'] for r in records}):
                                raise MetricResolutionError(f'{doc.company_name}: missing compatible {metric} observations for the requested periods')
                            if request.period_count:
                                if len(records)<request.period_count:raise MetricResolutionError('Requested period count is not evidenced for every metric')
                                records=records[-request.period_count:]
                            metric_series.append(records)
                        if len(metric_series)>1:build_comparison(metric_series,metric)
                        all_series.extend(metric_series)
                    series=all_series
                    payload={'kind':'table','metricIds':metrics,'columns':['Company','Metric','Period','Value','Unit','Scope','Status'],
                             'rows':[[r['entity'],r['metricId'],r['period'],r['value'],r['unit'],r['scope'],r['status']] for records in series for r in records],
                             'sources':[source for records in series for r in records for source in r['evidence']],
                             'title':' vs '.join(doc.company_name for doc in docs)+' · Financial metrics'}
                else:
                    series = []
                    for doc in docs:
                        records = resolve_metric_series(db, doc.document_uid, request.metric_id, request.years)
                        if request.years:
                            missing = sorted(set(request.years) - {r['year'] for r in records})
                            if missing:
                                raise MetricResolutionError(f"{doc.company_name}: requested fiscal years unavailable: {missing}. Available evidenced years: {[r['year'] for r in records]}. No missing values were invented.")
                        if request.period_count:
                            if len(records) < request.period_count:
                                raise MetricResolutionError(f"Requested {request.period_count} annual periods, but only {len(records)} are evidenced: {[r['year'] for r in records]}.")
                            records = records[-request.period_count:]
                        if not records:
                            raise MetricResolutionError('No compatible sourced periods were found')
                        series.append(records)
                    if request.action_type == 'create_chart':
                        payload = build_comparison(series,request.metric_id,request.growth) if len(series)>1 else build_chart(series[0],request.metric_id,request.growth)
                        payload['kind'] = request.chart_kind
                    else:
                        if len(series)>1:
                            build_comparison(series,request.metric_id,request.growth)  # The same comparison contract governs tables.
                        if request.growth:
                            charts=[build_chart(records,request.metric_id,True) for records in series]
                            table_rows=[[records[0]['entity'],point['period'],point['value'],'%',records[0]['scope'],'derived'] for records,chart in zip(series,charts) for point in chart['data']]
                        else:
                            table_rows=[[r['entity'],r['period'],r['value'],r['unit'],r['scope'],r['status']] for records in series for r in records]
                        payload={'kind':'table','metricId':request.metric_id,'columns':['Company','Period','Value','Unit','Scope','Status'],
                                 'rows':table_rows, 'sources':[source for records in series for r in records for source in r['evidence']],
                                 'title':' vs '.join(doc.company_name for doc in docs)+' · '+series[0][0]['metricId']}
            except MetricResolutionError as exc:
                raise HTTPException(422, str(exc)) from exc
            intent={'version':1,'document_ids':doc_ids,'metric_ids':['revenue_growth'] if request.growth else metrics,
                    'years':sorted({r['year'] for records in series for r in records}),
                    'operation':'growth' if request.growth else 'reported','comparison':len(doc_ids)>1}
            payload['financialContext']=intent
            action_audit={'financial_context':intent,'document_labels':{doc.document_uid:doc.company_name for doc in docs}}
            if request.title:
                payload['title'] = request.title
            row = FinWorkspaceArtifact(
                artifact_uid='FIN-' + uuid.uuid4().hex[:24], owner_sub=user_sub,
                kind=payload['kind'], title=payload['title'], document_ids_json=doc_ids,
                payload_json=payload, pinned=False, conversation_uid=request.conversation_id,
                idempotency_key=request.idempotency_key)
            db.add(row); db.commit(); db.refresh(row)
            response = serialize(row)
            # The action and its provenance are part of the persistent conversation.
            if request.conversation_id:
                if request.original_query:
                    conversation_service.add_message(request.conversation_id, 'user', request.original_query)
                verb = 'chart' if request.action_type == 'create_chart' else 'table'
                explanation = f"Created a sourced {verb}: **{row.title}**. Values come from reported document metrics; inspect the source links or pin this artifact to your dashboard."
                conversation_service.add_message(request.conversation_id, 'assistant', explanation, 'ACTION',
                    {'artifact':response, 'route':'ACTION','audit':action_audit})
            return {'artifact':response, 'audit':action_audit, 'replayed':False, 'answer': f"Created {response['title']} from traceable financial records."}
        if request.action_type == 'delete_widget':
            old = serialize(existing)
            db.delete(existing); db.commit()
            return {'deleted':True, 'artifact':old}
        if request.action_type == 'set_chart_type':
            if existing.kind not in ('line', 'bar'):
                raise HTTPException(422, 'Only an existing sourced chart can change chart type')
            payload = {**existing.payload_json, 'kind':request.chart_kind}
            if request.show_growth:
                from app.finance.resolver import growth_pct
                points = [dict(point) for point in payload.get('data', [])]
                for index, point in enumerate(points):
                    previous = points[index-1] if index else None
                    point['yoyGrowth'] = None
                    if previous and str(point['period']).isdigit() and str(previous['period']).isdigit() and int(point['period'])-int(previous['period']) == 1:
                        for key in [entry['key'] for entry in payload.get('series', [])] or ['value']:
                            try: point['yoyGrowth' if key=='value' else key+'_yoy'] = float(growth_pct(previous[key], point[key]))
                            except MetricResolutionError: pass  # A zero baseline has no defined growth.
                payload.update(data=points, showGrowth=True)
            existing.kind = request.chart_kind
            existing.payload_json = payload
        elif request.action_type == 'rename_widget':
            if not request.title:
                raise HTTPException(422, 'New title is required')
            existing.title = request.title
            existing.payload_json = {**existing.payload_json, 'title':request.title}
        elif request.action_type in ('pin_dashboard_widget', 'unpin_dashboard_widget'):
            if request.title:
                existing.title = request.title
                existing.payload_json = {**existing.payload_json, 'title':request.title}
            existing.pinned = request.action_type == 'pin_dashboard_widget'
        existing.updated_at = datetime.now(timezone.utc)
        db.commit(); db.refresh(existing)
        result = serialize(existing)
        if request.conversation_id:
            if request.original_query:
                conversation_service.add_message(request.conversation_id, 'user', request.original_query)
            conversation_service.add_message(request.conversation_id, 'assistant', f"Updated saved artifact: **{existing.title}**.", 'ACTION', {'artifact':result,'route':'ACTION','audit':{'financial_context':existing.payload_json.get('financialContext')}})
        return {'artifact':result, 'audit':{'financial_context':existing.payload_json.get('financialContext')}, 'replayed':False, 'answer':f"Updated saved artifact: {existing.title}."}
