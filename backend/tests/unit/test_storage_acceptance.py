"""Lifecycle and source-identity regressions; no live credentials or transports."""
from datetime import datetime, timezone, timedelta
import pytest
from sqlalchemy import select
from app.db.models import DocumentRecord, FinWorkspaceArtifact
from app.db.scope import database_scope
from test_authenticated_two_user_isolation import signed_workspace
from test_cloud_storage_cache import s3, redis_cache


def test_intent_survives_failed_upload_and_blocks_transport_if_sql_unavailable(signed_workspace,s3,monkeypatch,tmp_path):
    from app.services import storage_lifecycle as lifecycle,object_storage as storage
    path=tmp_path/'synthetic.pdf';path.write_bytes(b'%PDF fixture')
    s3.fail=True
    with database_scope('auth0|fixture-alice'),pytest.raises(storage.StorageUnavailable):
        lifecycle.upload(path,'auth0|fixture-alice')
    with signed_workspace.sessions() as db:
        rows=db.scalars(select(FinWorkspaceArtifact).where(FinWorkspaceArtifact.kind==lifecycle.KIND)).all()
        assert len(rows)==1 and rows[0].payload_json['state']=='planned'
        assert rows[0].payload_json['automatic_purge'] is False
    s3.fail=False
    def unavailable():raise RuntimeError('private database bind values')
    monkeypatch.setattr(lifecycle,'SessionLocal',unavailable)
    with database_scope('auth0|fixture-alice'),pytest.raises(storage.StorageUnavailable) as error:
        lifecycle.upload(path,'auth0|fixture-alice')
    assert not s3.objects and 'private database' not in str(error.value) and path.exists()


def test_failed_metadata_handoff_leaves_recoverable_owner_intent(signed_workspace,s3,monkeypatch,tmp_path):
    from app.services import stored_reports,storage_lifecycle as lifecycle
    monkeypatch.setattr(stored_reports,'SessionLocal',signed_workspace.sessions)
    path=tmp_path/'synthetic.pdf';path.write_bytes(b'%PDF fixture report')
    checks=iter([True,False])
    monkeypatch.setattr(stored_reports,'_authorized',lambda *a:next(checks))
    with database_scope('auth0|fixture-alice'),pytest.raises(PermissionError):
        stored_reports.persist(path,'auth0|fixture-alice',filename='report.pdf',media_type='application/pdf')
    assert len(s3.objects)==1
    with signed_workspace.sessions() as db:
        rows=db.scalars(select(FinWorkspaceArtifact)).all()
        assert len(rows)==1 and rows[0].kind==lifecycle.KIND


def test_inventory_never_purges_unreferenced_or_retired_objects(signed_workspace,s3,tmp_path):
    from app.services import storage_lifecycle as lifecycle,object_storage as storage
    w=signed_workspace;owner='auth0|fixture-alice'
    path=tmp_path/'synthetic.pdf';path.write_bytes(b'%PDF fixture')
    with database_scope(owner):
        refs=[lifecycle.upload(path,owner) for _ in range(4)]
        with w.sessions() as db:
            db.query(DocumentRecord).filter_by(document_uid='A').one().stored_path=refs[0]
            lifecycle.retire(db,owner,refs[1],reason='document_replaced')
            db.commit()
        objects=storage.list_objects(owner)['objects']
        old=(datetime.now(timezone.utc)-timedelta(days=40)).isoformat()
        for obj in objects:obj['last_modified']=old
        objects[2]['last_modified']=None
        report=lifecycle.inventory(owner,objects)
        assert [r['state'] for r in report]==['referenced','retention_hold','unverified_age','orphan_review_candidate']
        assert not any(r['automatic_purge'] for r in report)
        assert len(s3.objects)==4
    with database_scope('auth0|fixture-bob'),pytest.raises(PermissionError):
        lifecycle.inventory('auth0|fixture-bob',objects)


def test_internal_ledger_is_not_a_widget_or_replayable_action(signed_workspace,s3,tmp_path,monkeypatch):
    from app.services import storage_lifecycle as lifecycle
    from app.fin.actions import service as actions
    from fastapi import HTTPException
    w=signed_workspace;owner='auth0|fixture-alice'
    monkeypatch.setattr(actions,'SessionLocal',w.sessions)
    with w.sessions() as db:
        db.add(FinWorkspaceArtifact(artifact_uid='STORE-private',owner_sub=owner,kind=lifecycle.KIND,
            title='Internal',document_ids_json=['A'],payload_json={'reference':'never serialize'},pinned=False,idempotency_key='internal-only'))
        db.commit()
    assert actions.list_artifacts(owner)==[]
    for kwargs in ({'artifact_id':'STORE-private'},{'artifact_id':'STORE-private','idempotency_key':'internal-only'}):
        request=actions.FinActionRequest(action_type='pin_dashboard_widget',**kwargs)
        with pytest.raises(HTTPException) as error:actions.execute(request,owner)
        assert error.value.status_code==404


def test_missing_original_does_not_remap_to_same_filename(signed_workspace,monkeypatch,tmp_path):
    from app.services import object_storage as storage
    w=signed_workspace;root=tmp_path/'workspace';(root/'storage/uploads').mkdir(parents=True)
    decoy=root/'storage/uploads/A.pdf';decoy.write_bytes(b'%PDF unrelated same name')
    monkeypatch.setattr(storage,'PROJECT_ROOT',root)
    with w.sessions() as db:
        row=db.query(DocumentRecord).filter_by(document_uid='A').one()
        row.stored_path=str(root/'storage/uploads/missing/A.pdf');expected=row.stored_path;db.commit()
    response=w.client.get('/api/documents/A/file',headers={'Authorization':'Bearer '+w.token('auth0|fixture-alice')})
    assert response.status_code==404 and b'unrelated' not in response.content
    with w.sessions() as db:assert db.query(DocumentRecord).filter_by(document_uid='A').one().stored_path==expected


def test_local_reference_outside_allowed_roots_is_not_served(signed_workspace,monkeypatch,tmp_path):
    from app.services import object_storage as storage
    monkeypatch.setattr(storage,'PROJECT_ROOT',tmp_path/'workspace')
    path=tmp_path/'outside.pdf';path.write_bytes(b'%PDF private outside root')
    w=signed_workspace
    with w.sessions() as db:
        db.query(DocumentRecord).filter_by(document_uid='A').one().stored_path=str(path);db.commit()
    response=w.client.get('/api/documents/A/file',headers={'Authorization':'Bearer '+w.token('auth0|fixture-alice')})
    assert response.status_code==404 and b'outside root' not in response.content


def test_delete_same_filename_does_not_remove_second_owners_rows(signed_workspace,monkeypatch):
    from app.services import document_delete_service as deletion
    w=signed_workspace
    monkeypatch.setattr(deletion,'SessionLocal',w.sessions)
    monkeypatch.setattr(deletion,'_delete_vector_rows',lambda ids:0)
    with w.sessions() as db:
        for row in db.scalars(select(DocumentRecord)):row.filename='same-name.pdf'
        db.commit()
    with database_scope('auth0|fixture-alice'):
        result=deletion.delete_knowledge_base('A')
    assert result['document_ids_removed']==['A']
    with w.sessions() as db:assert db.query(DocumentRecord).filter_by(document_uid='B').count()==1


def test_negative_cache_reuse_does_not_invent_avoided_provider_calls(redis_cache,monkeypatch):
    from app.data import web_research as web,research_providers as providers
    from app.services import cache_service as cache
    monkeypatch.setattr(web,'_CACHE',{});monkeypatch.setattr(web,'_REQUESTS',[])
    monkeypatch.setattr(providers,'research_search',lambda *a:{'available':False,'attempted':False,'sources':[],'usage':[]})
    web.search_company('ITC');web.search_company('ITC')
    assert cache.metrics()['research_results_reused']==1 and cache.metrics()['provider_calls_avoided']==0


def test_hybrid_cache_counts_actual_recorded_requests_and_invalidates_on_code_change(redis_cache,monkeypatch):
    from app.data import web_research as web,research_providers as providers
    from app.services import cache_service as cache
    monkeypatch.setattr(web,'_CACHE',{});monkeypatch.setattr(web,'_REQUESTS',[])
    revision=['v1'];calls=[]
    monkeypatch.setattr(cache,'code_version',lambda *a:revision[0])
    monkeypatch.setattr(providers,'research_search',lambda *a:calls.append(1) or
        {'available':True,'attempted':True,'sources':[],'usage':[{'provider_requests':1},{'provider_requests':1}]})
    web.search_company('ITC',provider='hybrid');web.search_company('ITC',provider='hybrid')
    assert cache.metrics()['provider_calls_avoided']==2 and len(calls)==1
    revision[0]='v2'
    web.search_company('ITC',provider='hybrid')
    assert len(calls)==2
