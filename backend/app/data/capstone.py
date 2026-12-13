"""Hash-pinned educational ingestion; never executes supplied generators/code."""
import hashlib
import re
from datetime import date
from decimal import Decimal
from pathlib import Path
import sqlglot
from sqlalchemy import select, Integer
from app.core.settings import PROJECT_ROOT
from app.db.session import SessionLocal
from app.db.models import DocumentRecord,DocumentChunk
from app.db.capstone_models import Portfolio,PortfolioHolding,AssetRiskLog,MarketIndicator,InvestmentDecision
from app.db.scope import database_scope

MODELS={m.__tablename__:m for m in (Portfolio,PortfolioHolding,AssetRiskLog,MarketIndicator,InvestmentDecision)}
POLICY_HASHES=['2048b4457905daea920e41b6baaff76050b307c07feba2486b973b8fef656b9b',
'297d2fb1d645da1ce738feea63bccc7e4aa2c611b40b656433caad1e3b21b038',
'9dd901a6905e7119b49855fb6166b01b6954bdb98431de06c62f29c3ba54da5f',
'771947a1c598081e4e30f931eba150f1903996677e0463a28ee4dc46b1a3c885',
'aa63204869d9379ded74ebbdafadab058d9593467188d5054216766cb98e7fa8',
'b1eddb494b0ed1ac210860ad28e1e94d353532b8b387fe4b04a32308ab799f08',
'5c8612dd464dbd10ad0c83fe6aaad37e91fdab13a0c5a1f05d5d1bc5f26fc277']
POLICY_IDS=[f'capstone-policy-{i:02d}' for i in range(1,8)]
REFERENCE_HASH='2dfeb5f14acf074a7af86e83d9afe068723494c2815884a5d0accb9f63fbc35c'


def _constant(node):
    if isinstance(node,sqlglot.exp.Boolean):return bool(node.this)
    if isinstance(node,sqlglot.exp.Literal):return node.this if node.is_string else Decimal(node.this)
    raise ValueError('Only literal starter data is accepted')


def starter_rows(root=None):
    path=Path(root or PROJECT_ROOT/'data/capstone')/'reference/capstone_finance_risk_and_investment_dataset.md'
    raw=path.read_bytes()
    # The hash covers the content with LF line endings: git stores LF, a Windows checkout has CRLF (v1.2: the
    # deployed Linux copy failed the CRLF-only hash, so "Load samples" never worked live).
    if hashlib.sha256(raw.replace(b'\r\n',b'\n')).hexdigest()!=REFERENCE_HASH:raise ValueError('Unverified starter reference')
    rows={n:[] for n in MODELS}
    for block in re.findall(r'```sql\s*(.*?)```',raw.decode('utf-8-sig'),re.S):
        for tree in sqlglot.parse(block,read='postgres'):
            if not isinstance(tree,sqlglot.exp.Insert):continue
            name=tree.this.this.name
            if name not in MODELS or not isinstance(tree.expression,sqlglot.exp.Values):raise ValueError('Invalid starter insert')
            columns=[c.name for c in tree.this.expressions]
            if set(columns)-set(MODELS[name].__table__.columns.keys()):raise ValueError('Invalid starter columns')
            for item in tree.expression.expressions:
                row=dict(zip(columns,(_constant(n) for n in item.expressions),strict=True))
                for key,value in row.items():
                    if key.endswith('_date') or key=='last_updated':row[key]=date.fromisoformat(value)
                    elif isinstance(MODELS[name].__table__.columns[key].type,Integer):
                        if value != int(value):raise ValueError('Non-integral starter identifier or risk score')
                        row[key]=int(value)
                rows[name].append(row)
    return rows


def initialize_portfolios(subject,root=None):
    if not subject or subject=='demo-public':raise ValueError('Private owner required')
    from app.db.identities import verified_identity
    with database_scope(subject):
        workspace_id=verified_identity(subject)
        counts={}
        with SessionLocal() as db:
            for name,rows in starter_rows(root).items():
                model=MODELS[name];pk=next(c.name for c in model.__table__.primary_key if c.name!='owner_sub')
                for values in rows:
                    if db.get(model,(subject,int(values[pk]))) is None:
                        db.add(model(owner_sub=subject,**values));db.flush()
                counts[name]=len(list(db.scalars(select(model).where(model.owner_sub==subject))))
            db.commit()
    return {'workspace_id':workspace_id,'tables':counts,'synthetic':True,'existing_rows_overwritten':False}


def ingest_policies(*,index_vectors=False,root=None):
    import pymupdf
    paths=sorted((Path(root or PROJECT_ROOT/'data/capstone')/'policies').glob('*.pdf'))
    if len(paths)!=7:raise ValueError('Exactly seven official policy PDFs required')
    results=[]
    with database_scope(system=True):
        for path,expected,uid in zip(paths,POLICY_HASHES,POLICY_IDS,strict=True):
            if hashlib.sha256(path.read_bytes()).hexdigest()!=expected:raise ValueError('Unverified policy PDF')
            chunks=[]
            with pymupdf.open(path) as pdf:
                for page_no,page in enumerate(pdf,1):
                    text=page.get_text().strip()
                    if not text:raise ValueError('Unreadable policy page')
                    metadata={'document_id':uid,'owner_sub':'demo-public','knowledge_kind':'educational_policy',
                        'page_number':page_no,'source_filename':path.name,'source_sha256':expected,'chunk_level':'leaf','parser':'PyMuPDF verified text'}
                    chunks.append({'chunk_uid':f'{uid}-{page_no:04d}','document_uid':uid,'chunk_text':text,
                        'company_name':'FinDoc educational policy','fiscal_year':2025,'page_number':page_no,
                        'source_filename':path.name,'content_type':'policy','metadata_json':metadata})
            with SessionLocal() as db:
                doc=db.scalar(select(DocumentRecord).where(DocumentRecord.document_uid==uid))
                if doc is None:
                    doc=DocumentRecord(document_uid=uid,owner_sub='demo-public',filename=path.name,stored_path=str(path.resolve()),
                        company_name='FinDoc educational policy',fiscal_year=2025,file_type='pdf',page_count=len(chunks),chunk_count=len(chunks),status='processed')
                    db.add(doc);db.add_all(DocumentChunk(**c) for c in chunks);db.commit()
                elif doc.owner_sub!='demo-public' or doc.chunk_count!=len(chunks):raise ValueError('Existing policy identity conflict')
                indexed=doc.vector_indexed
            if index_vectors and not indexed:
                from app.services.ingestion_service import index_chunks_vector
                indexed=index_chunks_vector(chunks)
                if indexed:
                    with SessionLocal() as db:
                        doc=db.scalar(select(DocumentRecord).where(DocumentRecord.document_uid==uid));doc.vector_indexed=True;db.commit()
            results.append({'document_id':uid,'pages':len(chunks),'vector_indexed':bool(indexed)})
    from app.services.policy_rules import clear_cache
    clear_cache()
    return results
