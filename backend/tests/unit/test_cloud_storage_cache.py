"""All cloud transports are fake; no developer bucket/cache/model calls."""
import io
import json
from types import SimpleNamespace
from pathlib import Path
import pytest
from app.db.scope import database_scope
from test_authenticated_two_user_isolation import signed_workspace


class FakeS3:
    def __init__(self): self.objects={}; self.calls=[]; self.fail=False
    def put_object(self,**kw):
        if self.fail: raise RuntimeError('secret credential and signed URL must never escape')
        self.objects[kw['Key']]={'bytes':kw['Body'].read(),'Metadata':kw['Metadata'],'ContentType':kw['ContentType']}
        self.calls.append(('put',kw['Key']))
    def head_object(self,**kw):
        if self.fail: raise RuntimeError('secret signed URL')
        obj=self.objects[kw['Key']]
        return {'ContentLength':len(obj['bytes']),**{k:v for k,v in obj.items() if k!='bytes'}}
    def get_object(self,**kw):
        return {**self.head_object(**kw),'Body':io.BytesIO(self.objects[kw['Key']]['bytes'])}
    def delete_object(self,**kw): self.objects.pop(kw['Key'],None)
    def list_objects_v2(self,**kw):
        return {'Contents':[{'Key':k,'Size':len(v['bytes'])} for k,v in self.objects.items() if k.startswith(kw['Prefix'])]}


class FakeRedis:
    def __init__(self): self.values={}; self.expiries={}; self.fail=False; self.calls=0
    def get(self,key):
        self.calls+=1
        if self.fail: raise RuntimeError('redis credential must never escape')
        return self.values.get(key)
    def set(self,key,value,ex=None,nx=False):
        if nx and key in self.values: return False
        self.values[key]=value; self.expiries[key]=ex; return True
    def delete(self,key): return self.values.pop(key,None) is not None
    def eval(self,script,count,key,*args):
        if 'incr' in script:
            value=int(self.values.get(key,0))+1;self.values[key]=value;return value
        if self.values.get(key)==args[0]: return self.delete(key)
        return 0


@pytest.fixture
def s3(monkeypatch):
    from app.services import object_storage as store
    transport=FakeS3()
    monkeypatch.setattr(store,'_client',lambda:transport)
    monkeypatch.setattr(store.settings,'r2_bucket_name','fixture-private')
    return transport


@pytest.fixture
def redis_cache(monkeypatch):
    from app.services import cache_service as cache
    transport=FakeRedis()
    monkeypatch.setattr(cache,'client',lambda:transport)
    monkeypatch.setattr(cache,'enabled',lambda:True)
    monkeypatch.setattr(cache,'_CIRCUIT_UNTIL',0)
    monkeypatch.setattr(cache,'_METRICS',__import__('collections').Counter())
    return transport


def test_original_roundtrip_owner_binding_and_corrupt_download_cleanup(s3,tmp_path):
    from app.services import object_storage as store
    original=tmp_path/'balance-sheet.pdf';original.write_bytes(b'%PDF-1.7 synthetic annual statement')
    with database_scope('alice'):
        ref=store.upload(original,'alice')
        assert 'alice' not in ref and original.name not in ref
        assert store.exists(ref,'alice') and store.metadata(ref,'alice')['sha256']==store.checksum(original)
        with store.materialize(ref,'alice') as copy:
            assert copy.read_bytes()==original.read_bytes()
        assert not copy.exists() and original.exists()
        assert len(store.list_objects('alice')['objects'])==1
    with database_scope('bob'):
        for fn in (store.download_temporary,store.metadata,store.exists,store.delete):
            with pytest.raises(PermissionError):fn(ref,'alice')
            with pytest.raises(PermissionError):fn(ref,'bob')
        assert not store.list_objects('bob')['objects']
    with database_scope('alice'):
        s3.objects[ref.split('fixture-private/')[1]]['bytes']=b'tampered'
        with pytest.raises(store.StorageUnavailable,match='verification failed'):store.download_temporary(ref,'alice')
        store.delete(ref,'alice')
    assert not s3.objects


def test_storage_failure_is_sanitized_and_keeps_original(s3,tmp_path):
    from app.services import object_storage as store
    original=tmp_path/'statement.pdf';original.write_bytes(b'%PDF synthetic');s3.fail=True
    with database_scope('alice'),pytest.raises(store.StorageUnavailable) as exc:
        store.upload(original,'alice')
    assert 'secret' not in str(exc.value) and original.exists()


def test_signed_upload_preview_and_cross_user_denial(signed_workspace,s3,monkeypatch,tmp_path):
    from app.services import object_storage as store
    from app.api import routes
    from app.db.models import DocumentRecord
    w=signed_workspace
    monkeypatch.setattr(store,'r2_enabled',lambda:True)
    saved_uploads=[]
    original_save=routes.save_upload
    def save_own_test_file(file):
        path=original_save(file);saved_uploads.append(path);return path
    monkeypatch.setattr(routes,'save_upload',save_own_test_file)
    captured=[]
    def worker(job,reference,filename,owner_sub=None):
        # The route passes the uploader so the worker can read its job under the production role (13 Nov fix).
        assert owner_sub=='auth0|fixture-alice'
        from app.db.scope import PRINCIPAL
        assert PRINCIPAL.get()=='auth0|fixture-alice'
        assert reference.startswith('r2://')
        with store.materialize(reference,PRINCIPAL.get()) as path:
            assert path.read_bytes().startswith(b'%PDF')
        captured.append(reference)
        with w.sessions() as db:
            row=db.query(DocumentRecord).filter_by(document_uid='A').one()
            row.stored_path=reference;db.commit()
    monkeypatch.setattr(routes,'run_ingestion_job',worker)
    alice={'Authorization':'Bearer '+w.token('auth0|fixture-alice')}
    response=w.client.post('/api/documents/upload',headers=alice,
        files={'file':('synthetic-financial.pdf',b'%PDF-1.7 synthetic revenue 100','application/pdf')})
    assert response.status_code==202 and len(captured)==1
    preview=w.client.get('/api/documents/A/file',headers=alice)
    assert preview.status_code==200 and preview.content.startswith(b'%PDF')
    for role in ('Analyst','Reviewer','Admin'):
        assert w.client.get('/api/documents/A/file',headers={'Authorization':'Bearer '+w.token('auth0|fixture-bob',role)}).status_code==404
    assert w.client.get('/api/documents/A/file').status_code==401
    s3.fail=True
    failed=w.client.post('/api/documents/upload',headers=alice,
        files={'file':('synthetic-financial.pdf',b'%PDF-1.7 sample','application/pdf')})
    assert failed.status_code==503 and len(captured)==1 and 'secret' not in failed.text
    # Clean only files this test itself created, never existing user uploads.
    for path in saved_uploads:path.unlink(missing_ok=True)


def test_cache_identity_ttls_owner_version_and_invalid_payloads(redis_cache):
    from app.services import cache_service as cache
    identity={'documents':['private-id'],'version':1,'query':'private question','model':'v1','assumptions':{'growth':.03}}
    with database_scope('alice'):
        key=cache.identity_key('retrieval-ranking',identity,owner='alice')
        assert all(value not in key for value in ('alice','private-id','private question'))
        assert cache.put('retrieval-ranking',identity,{'ids':['chunk1']},ttl=45,owner='alice')
        assert redis_cache.expiries[key]==45
        assert cache.get('retrieval-ranking',identity,owner='alice')=={'ids':['chunk1']}
        assert cache.get('retrieval-ranking',{**identity,'version':2},owner='alice') is None
        assert not cache.put('retrieval-ranking',identity,'x'*(cache.MAX_PAYLOAD+1),ttl=60,owner='alice')
        redis_cache.values[key]=b'{invalid json'
        assert cache.get('retrieval-ranking',identity,owner='alice') is None
    with database_scope('bob'):
        with pytest.raises(PermissionError):cache.get('retrieval-ranking',identity,owner='alice')
        assert cache.get('retrieval-ranking',identity,owner='bob') is None


def test_cache_outage_fails_open_without_repeated_connections(redis_cache):
    from app.services import cache_service as cache
    redis_cache.fail=True;calls=[]
    with database_scope('alice'):
        assert cache.get_or_compute('financial-calculation',{'input':1},lambda:calls.append(1) or {'value':42},ttl=60,owner='alice')=={'value':42}
        assert cache.get_or_compute('financial-calculation',{'input':1},lambda:calls.append(1) or {'value':43},ttl=60,owner='alice')=={'value':43}
    assert len(calls)==2 and redis_cache.calls==1
    assert cache.metrics()['failures']==1


def test_stampede_owner_token_and_shared_request_budget(redis_cache):
    from app.services import cache_service as cache
    with cache.lease('public-research',{'issuer':'ITC'}) as acquired:
        assert acquired
        with cache.lease('public-research',{'issuer':'ITC'}) as second:assert not second
        assert len(redis_cache.values)==1
    assert not redis_cache.values
    assert [cache.admit('news',limit=2,seconds=60) for _ in range(3)]==[True,True,False]


def test_research_cache_hit_has_no_new_provider_charges(redis_cache,monkeypatch):
    from app.data import web_research as web,research_providers as providers
    monkeypatch.setattr(web,'_CACHE',{});monkeypatch.setattr(web,'_REQUESTS',[])
    calls=[]
    monkeypatch.setattr(providers,'research_search',lambda *a:calls.append(a) or
        {'available':True,'attempted':True,'sources':[{'url':'https://fixture.invalid/article'}],'usage':[{'credits':1}]})
    first=web.search_company('ITC')
    web._CACHE.clear()
    second=web.search_company('ITC')
    assert first['provider_request_made'] and second['cache_layer']=='redis'
    assert not second['provider_request_made'] and second['usage']==[] and len(calls)==1
    assert second['cached_usage']==first['usage']
    third=web.search_company('ITC')
    assert third['cache_hit'] and not third['provider_request_made'] and len(calls)==1
    assert __import__('app.services.cache_service',fromlist=['metrics']).metrics()['provider_calls_avoided']==2


def test_copied_tls_cli_configuration_is_parsed_without_executing_commands():
    from app.services.cache_service import connection_url
    assert connection_url('redis-cli --tls -u redis://default:fixture@cache.invalid:6379')=='rediss://default:fixture@cache.invalid:6379'
    assert connection_url('rediss://default:fixture@cache.invalid:6379')=='rediss://default:fixture@cache.invalid:6379'
    for value in ('redis-cli --tls -u redis://fixture ; whoami','redis-cli -u redis://fixture','redis-cli --tls -u $(whoami) extra'):
        with pytest.raises(RuntimeError):connection_url(value)


def test_embedding_cache_reuses_only_current_owner_vectors(redis_cache,monkeypatch):
    from app.services.embedding_cache import embedding_cache
    from app.core.settings import settings
    monkeypatch.setattr(settings,'embed_dim',3)
    kv=embedding_cache()
    with database_scope('alice'):
        kv.put('private identical financial statement',{'vector':[0.1,0.2,0.3]})
        assert kv.get('private identical financial statement')=={'vector':[0.1,0.2,0.3]}
    with database_scope('bob'):assert kv.get('private identical financial statement') is None
    with database_scope():assert kv.get('private identical financial statement') is None
    assert all('private identical financial statement' not in key for key in redis_cache.values)


def test_cached_retrieval_reauthorizes_sources_and_stores_no_passages(redis_cache,monkeypatch):
    from llama_index.core.schema import TextNode,NodeWithScore
    from app.services.retrieval.fusion import FusionRetriever
    node=TextNode(id_='A-1',text='Private revenue evidence 100',metadata={'document_id':'A','page_number':1})
    retriever=FusionRetriever();reads=[];bm25=[];source=[node]
    monkeypatch.setattr(retriever,'_nodes',lambda *a:reads.append(True) or list(source))
    monkeypatch.setattr(retriever,'_bm25',lambda *a,**kw:bm25.append(True) or [NodeWithScore(node=node,score=1)])
    monkeypatch.setattr(retriever,'_vector',lambda *a,**kw:[])
    monkeypatch.setattr(retriever,'_expand_context',lambda selected,query:selected)
    with database_scope('alice'):
        first=retriever.retrieve('revenue',owner_sub='alice',use_model_rerank=False)
        computed=len(bm25)
        assert first and retriever.retrieve('revenue',owner_sub='alice',use_model_rerank=False)==first
        assert len(bm25)==computed and len(reads)==2
        assert 'Private revenue evidence' not in json.dumps(list(redis_cache.values.values()),default=str)
        source.clear()
        assert retriever.retrieve('revenue',owner_sub='alice',use_model_rerank=False)==[]
        assert len(reads)==3


def test_generated_report_download_rechecks_owner_and_source_revocation(signed_workspace,s3,monkeypatch,tmp_path):
    from app.services import stored_reports as reports
    from app.db.models import DocumentRecord
    w=signed_workspace;monkeypatch.setattr(reports,'SessionLocal',w.sessions)
    pdf=tmp_path/'generated.pdf';pdf.write_bytes(b'%PDF-1.7 generated test report')
    with database_scope('auth0|fixture-alice'):
        uid=reports.persist(pdf,'auth0|fixture-alice',filename='analysis.pdf',media_type='application/pdf',document_ids=['A'])
    alice={'Authorization':'Bearer '+w.token('auth0|fixture-alice')}
    bob={'Authorization':'Bearer '+w.token('auth0|fixture-bob','Admin')}
    listed=w.client.get('/api/storage/reports',headers=alice)
    assert listed.status_code==200 and listed.json()['reports'][0]['report_id']==uid
    assert 'r2://' not in listed.text
    assert w.client.get(f'/api/storage/reports/{uid}/file',headers=alice).content==pdf.read_bytes()
    assert w.client.get(f'/api/storage/reports/{uid}/file',headers=bob).status_code==404
    assert w.client.get('/api/storage/reports',headers=bob).json()=={'reports':[]}
    with w.sessions() as db:
        db.delete(db.query(DocumentRecord).filter_by(document_uid='A').one());db.commit()
    assert w.client.get(f'/api/storage/reports/{uid}/file',headers=alice).status_code==404


def test_r2_migration_preserves_ids_and_files_and_rolls_back(signed_workspace,s3,monkeypatch,tmp_path):
    import importlib.util
    from app.services import object_storage as storage
    from app.db.models import DocumentRecord,DocumentChunk,IngestionJob
    from app.core.settings import PROJECT_ROOT
    module_spec=importlib.util.spec_from_file_location('r2_migrate',PROJECT_ROOT/'scripts/maintenance/migrate_originals_to_r2.py')
    module=importlib.util.module_from_spec(module_spec);module_spec.loader.exec_module(module)
    monkeypatch.setattr(storage,'PROJECT_ROOT',tmp_path)
    path=tmp_path/'storage/uploads/owned.pdf';path.parent.mkdir(parents=True);path.write_bytes(b'%PDF-1.7 original financial statement')
    w=signed_workspace
    with w.sessions() as db:
        row=db.query(DocumentRecord).filter_by(document_uid='A').one();row.stored_path=str(path);db.commit()
        before_id=row.id
    entry={'document_id':'A','owner':'auth0|fixture-alice','local_path':str(path),
        'original_reference':str(path),'sha256':storage.checksum(path),'bytes':path.stat().st_size,'state':'planned'}
    assert module.migrate_entry(entry)=='changed'
    assert module.migrate_entry(entry)=='unchanged'
    with w.sessions() as db:
        row=db.query(DocumentRecord).filter_by(document_uid='A').one()
        assert row.id==before_id and row.stored_path.startswith('r2://')
        assert db.query(DocumentChunk).filter_by(document_uid='A').count()==1
    assert path.exists()
    assert module.migrate_entry(entry,rollback=True)=='changed'
    assert path.exists() and len(s3.objects)==1
    with w.sessions() as db:
        assert db.query(DocumentRecord).filter_by(document_uid='A').one().stored_path==str(path)
    path.write_bytes(b'changed since migration')
    with pytest.raises(ValueError,match='changed'):module.migrate_entry(entry)


def test_research_export_paths_are_unique_for_equal_company_names(monkeypatch):
    from app.services.research_export_service import ResearchExportService
    service=ResearchExportService()
    monkeypatch.setattr(service,'_brief',lambda uid,kind:{'company':'Same Company','brief_type':kind,'brief':uid})
    monkeypatch.setattr(service,'_pdf',lambda path,payload:path.write_text(payload['brief']))
    paths=[]
    try:
        paths=[service.export('alice-source','CFO','pdf'),service.export('bob-source','CFO','pdf')]
        assert paths[0]!=paths[1] and paths[0].name==paths[1].name
        assert paths[0].read_text()=='alice-source' and paths[1].read_text()=='bob-source'
    finally:
        for path in paths:path.unlink(missing_ok=True);path.parent.rmdir()


def test_cache_admin_metrics_require_admin_and_do_not_expose_keys(signed_workspace,redis_cache):
    from app.services import cache_service as cache
    w=signed_workspace
    with database_scope('auth0|fixture-alice'):
        cache.put('financial-calculation',{'private-source':'secret question'},{'value':1234},ttl=60,owner='auth0|fixture-alice')
    assert w.client.get('/api/admin/cache').status_code==401
    analyst={'Authorization':'Bearer '+w.token('auth0|fixture-bob')}
    assert w.client.get('/api/admin/cache',headers=analyst).status_code==403
    admin={'Authorization':'Bearer '+w.token('auth0|fixture-bob','Admin')}
    response=w.client.get('/api/admin/cache',headers=admin)
    assert response.status_code==200 and response.json()['writes']==1
    assert all(value not in response.text for value in ('secret question','private-source','fixture-alice','redis://','rediss://'))


def test_signed_pdf_upload_runs_real_ingestion_and_page_cited_bm25(signed_workspace,s3,monkeypatch,tmp_path):
    from reportlab.pdfgen.canvas import Canvas
    from app.services import ingestion_service as ingest,object_storage as storage,structured_extraction_service
    from app.services.retrieval.fusion import FusionRetriever
    from app.db.models import DocumentRecord
    from app.api import routes
    w=signed_workspace
    monkeypatch.setattr(ingest,'SessionLocal',w.sessions)
    monkeypatch.setattr(ingest.settings,'azure_openai_api_key','')
    monkeypatch.setattr(ingest.settings,'llama_cloud_api_key','')
    monkeypatch.setattr(structured_extraction_service.structured_extractor,'extract',lambda uid:{'metrics':[],'warnings':['No model extraction in offline test']})
    monkeypatch.setattr(storage,'r2_enabled',lambda:True)
    pdf=tmp_path/'Synthetic_QA_2025.pdf'
    document=Canvas(str(pdf));document.drawString(40,790,'Synthetic QA Company Financial Statement FY2025')
    document.drawString(40,760,'Revenue was INR 100 million. Operating profit was INR 25 million.');document.save()
    staged=[];original_save=routes.save_upload
    def save(file):
        path=original_save(file);staged.append(path);return path
    monkeypatch.setattr(routes,'save_upload',save)
    alice={'Authorization':'Bearer '+w.token('auth0|fixture-alice')}
    try:
        response=w.client.post('/api/documents/upload',headers=alice,files={'file':(pdf.name,pdf.read_bytes(),'application/pdf')})
        assert response.status_code==202
        status=w.client.get('/api/documents/ingestion/'+response.json()['job_id'],headers=alice).json()
        assert status['status']=='completed' and not status['result']['vector_indexed']
        uid=status['result']['document_uid']
        with w.sessions() as db:
            row=db.query(DocumentRecord).filter_by(document_uid=uid).one()
            assert row.stored_path.startswith('r2://') and row.page_count==1
        retriever=FusionRetriever(document_ids=[uid]);monkeypatch.setattr(retriever,'_vector',lambda *a,**kw:[])
        with database_scope('auth0|fixture-alice'):
            evidence=retriever.retrieve('What was revenue in 2025?',document_id=uid,owner_sub='auth0|fixture-alice',use_model_rerank=False)
        assert evidence and any('100 million' in r.text for r in evidence)
        assert all(r.page_number==1 and r.source_filename==pdf.name and r.document_id==uid for r in evidence)
        preview=w.client.get('/api/documents/'+uid+'/file',headers=alice)
        assert preview.status_code==200 and preview.content==pdf.read_bytes()
        bob={'Authorization':'Bearer '+w.token('auth0|fixture-bob','Admin')}
        assert w.client.get('/api/documents/'+uid+'/file',headers=bob).status_code==404
    finally:
        for path in staged:path.unlink(missing_ok=True)


def test_worker_reads_its_job_as_the_owner_when_system_scope_sees_nothing(monkeypatch):
    """Production role findoc_app: the system scope cannot bypass row security, so the job is read as its owner."""
    from types import SimpleNamespace
    from app.services import ingestion_job_service as ijs
    from app.db.scope import PRINCIPAL, SYSTEM
    seen = []

    class FakeSession:
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def scalar(self, stmt):
            seen.append((SYSTEM.get(), PRINCIPAL.get()))
            if SYSTEM.get():
                return None                                  # what findoc_app sees under the system scope
            return SimpleNamespace(user_sub='auth0|alice', stored_path='p', filename='f.pdf')
    monkeypatch.setattr(ijs, 'SessionLocal', FakeSession)
    ran = []
    wrapped = ijs.owned_ingestion(lambda job, path, filename: ran.append(PRINCIPAL.get()))
    wrapped('J1', 'p', 'f.pdf', owner_sub='auth0|alice')
    assert ran == ['auth0|alice'] and seen == [(True, ''), (False, 'auth0|alice')]
    import pytest
    with pytest.raises(PermissionError):
        wrapped('J1', 'p', 'f.pdf')                         # no owner given and system scope blind: refused


def test_a_job_whose_worker_died_becomes_retryable(monkeypatch):
    from datetime import datetime, timedelta, timezone
    from types import SimpleNamespace
    from app.services import ingestion_job_service as ijs
    old = datetime.now(timezone.utc) - timedelta(minutes=30)
    rows = {"run": SimpleNamespace(job_uid="J", user_sub="u", status="running", stage="chunking", updated_at=old, message="", error=None),
            "wait": SimpleNamespace(job_uid="W", user_sub="u", status="queued", stage="queued", updated_at=old, message="", error=None)}

    class FakeSession:
        current = None
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def scalar(self, stmt): return FakeSession.current
        def commit(self): pass
    monkeypatch.setattr(ijs, "SessionLocal", FakeSession)
    monkeypatch.setattr(ijs, "_serialize", lambda r: {"status": r.status, "stage": r.stage})
    FakeSession.current = rows["run"]
    assert ijs.get_ingestion_job("J", "u") == {"status": "failed", "stage": "interrupted"}
    # A job "in line" refreshes its message every few seconds; one quiet for 30 minutes lost its worker too.
    FakeSession.current = rows["wait"]
    assert ijs.get_ingestion_job("W", "u")["status"] == "failed"
    fresh = SimpleNamespace(job_uid="F", user_sub="u", status="queued", stage="queued", updated_at=datetime.now(timezone.utc),
                            message="", error=None)
    FakeSession.current = fresh
    assert ijs.get_ingestion_job("F", "u") == {"status": "queued", "stage": "queued", "queue": None}   # still waiting: left alone


def test_oversized_pdf_is_refused_politely_before_parsing(tmp_path, monkeypatch):
    from pypdf import PdfWriter
    from app.services import ingestion_service as ing
    writer = PdfWriter()
    for _ in range(5):
        writer.add_blank_page(width=200, height=200)
    pdf = tmp_path / "big.pdf"
    with pdf.open("wb") as fh:
        writer.write(fh)
    monkeypatch.setattr(ing.settings, "max_ingest_pages", 3)
    import pytest
    with pytest.raises(ing.DocumentTooLarge, match="financial statements section"):
        ing.check_page_limit(pdf)
    monkeypatch.setattr(ing.settings, "max_ingest_pages", 0)
    ing.check_page_limit(pdf)                                   # no limit: accepted


def test_vectors_are_embedded_and_inserted_in_batches(monkeypatch):
    import sys, types
    from app.services import ingestion_service as ing
    calls = {"embed": [], "add": []}

    class Embed:
        def __init__(self, **k): pass
        def get_text_embedding_batch(self, texts):
            calls["embed"].append(len(texts)); return [[0.0] * 3 for _ in texts]

    class Store:
        @classmethod
        def from_params(cls, **k): return cls()
        def add(self, nodes): calls["add"].append(len(nodes))
    monkeypatch.setitem(sys.modules, "llama_index.embeddings.azure_openai", types.SimpleNamespace(AzureOpenAIEmbedding=Embed))
    monkeypatch.setitem(sys.modules, "llama_index.vector_stores.postgres", types.SimpleNamespace(PGVectorStore=Store))
    monkeypatch.setattr(ing.settings, "azure_openai_api_key", "x")
    monkeypatch.setattr(ing.settings, "vector_batch_size", 64)
    chunks = [{"chunk_text": f"t{i}", "chunk_uid": f"c{i}", "metadata_json": {}} for i in range(150)]
    chunks.append({"chunk_text": "parent", "chunk_uid": "p", "metadata_json": {"chunk_level": "page_parent"}})
    assert ing.index_chunks_vector(chunks)
    assert calls["embed"] == [64, 64, 22] and calls["add"] == [64, 64, 22]


def test_upload_over_the_page_limit_is_refused_at_once_with_the_real_page_count(signed_workspace, monkeypatch):
    from pypdf import PdfWriter
    import io
    from app.api import routes
    from app.services import ingestion_service as ing
    w = signed_workspace
    writer = PdfWriter()
    for _ in range(6):
        writer.add_blank_page(width=200, height=200)
    buf = io.BytesIO(); writer.write(buf)
    monkeypatch.setattr(ing.settings, "max_ingest_pages", 5)
    started = []
    monkeypatch.setattr(routes, "run_ingestion_job", lambda *a, **k: started.append(a))
    saved = []
    original_save = routes.save_upload
    monkeypatch.setattr(routes, "save_upload", lambda f: saved.append(original_save(f)) or saved[-1])
    alice = {'Authorization': 'Bearer ' + w.token('auth0|fixture-alice')}
    response = w.client.post('/api/documents/upload', headers=alice,
                             files={'file': ('long-report.pdf', buf.getvalue(), 'application/pdf')})
    assert response.status_code == 413
    assert response.json()['detail'].startswith('This report has 6 pages. FinDoc reads PDF reports up to 5 pages (max 25 MB).')
    assert not started and saved and not saved[0].exists()          # no job, and the stored copy is removed


def test_oversized_file_message_names_its_size(monkeypatch):
    import pytest
    from app.services import ingestion_service as ing
    with pytest.raises(ing.DocumentTooLarge, match=r"^This file is 31 MB\. FinDoc reads PDF reports up to 150 pages \(max 25 MB\)\."):
        ing.check_size_limit(31 * 2**20)
    ing.check_size_limit(24 * 2**20)
