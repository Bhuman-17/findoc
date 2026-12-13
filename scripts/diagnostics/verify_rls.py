"""Actual PostgreSQL policy proof in a transaction rolled back in full."""
import json,sys,uuid
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT/'backend'))
from sqlalchemy import text
from app.db.session import engine
from app.db.row_security import policy_statements
from app.db.scope import database_scope


def verify():
    schema='findoc_rls_probe_'+uuid.uuid4().hex[:12]
    with database_scope(system=True),engine.connect() as c:
        tx=c.begin()
        try:
            c.execute(text(f'CREATE SCHEMA "{schema}"'))
            direct={'findoc_documents':'owner_sub','findoc_conversations':'user_sub',
                'findoc_query_audit':'user_sub','findoc_handoffs':'user_sub','findoc_ingestion_jobs':'user_sub',
                'findoc_watchlist':'user_sub','findoc_fin_workspace_artifacts':'owner_sub',
                'findoc_board_runs':'owner_sub','findoc_board_events':'owner_sub','findoc_board_tools':'owner_sub',
                'findoc_board_checkpoints':'owner_sub','findoc_workspace_identities':'auth_subject',
                'portfolios':'owner_sub','portfolio_holdings':'owner_sub','asset_risk_logs':'owner_sub',
                'market_indicators':'owner_sub','investment_decisions':'owner_sub',
                'findoc_document_table_rows':'owner_sub','findoc_pinned_charts':'owner_sub','findoc_metric_choices':'owner_sub','findoc_user_memory':'owner_sub'}
            children=['findoc_document_chunks','findoc_document_metrics','findoc_document_segments','findoc_document_risks','findoc_document_quality']
            tables=list(direct)+children+['findoc_messages','findoc_research_artifacts','data_findoc_vectors']
            for name,col in direct.items():
                extra=', document_uid text' if name in ('findoc_documents','findoc_document_table_rows') else ''
                c.execute(text(f'CREATE TABLE "{schema}"."{name}"(id integer PRIMARY KEY,{col} text{extra})'))
                for key,subject in [(1,'fixture-a'),(2,'fixture-b'),(3,'demo-public'),(4,None)]:
                    extra_value=",'doc-"+str(key)+"'" if extra else ''
                    c.execute(text(f'INSERT INTO "{schema}"."{name}" VALUES (:id,:subject{extra_value})'),{'id':key,'subject':subject})
                if name=='findoc_document_table_rows':
                    # Decoy: a row labelled demo-public whose parent document belongs to fixture-b. Nobody may read it.
                    c.execute(text(f"INSERT INTO \"{schema}\".\"{name}\" VALUES (5,'demo-public','doc-2')"))
            for name in children:
                extra=',chunk_uid text' if name=='findoc_document_chunks' else ''
                c.execute(text(f'CREATE TABLE "{schema}"."{name}"(id integer PRIMARY KEY,document_uid text{extra})'))
                for key in range(1,5):c.execute(text(f'INSERT INTO "{schema}"."{name}" VALUES (:id,:doc'+(", 'chunk-"+str(key)+"'" if extra else '')+')'),{'id':key,'doc':'doc-'+str(key)})
            c.execute(text(f'CREATE TABLE "{schema}".findoc_messages(id integer PRIMARY KEY,conversation_id integer)'))
            c.execute(text(f'INSERT INTO "{schema}".findoc_messages VALUES (1,1),(2,2),(3,3),(4,4)'))
            c.execute(text(f'CREATE TABLE "{schema}".findoc_research_artifacts(id integer PRIMARY KEY,document_ids_json json)'))
            c.execute(text(f'CREATE TABLE "{schema}".data_findoc_vectors(id integer PRIMARY KEY,metadata_ jsonb,node_id text)'))
            for key in range(1,5):
                c.execute(text(f'INSERT INTO "{schema}".findoc_research_artifacts VALUES (:id,CAST(:docs AS json))'),{'id':key,'docs':json.dumps(['doc-'+str(key)]) if key<4 else '[]'})
                c.execute(text(f'INSERT INTO "{schema}".data_findoc_vectors VALUES (:id,CAST(:md AS jsonb),:node)'),{'id':key,'md':json.dumps({'document_id':'None'}),'node':'chunk-'+str(key)})
            for sql in policy_statements(tables,schema=schema):c.execute(text(sql))
            results=[]
            for user in ('fixture-a','fixture-b',''):
                c.execute(text("SELECT set_config('findoc.system','off',true),set_config('findoc.subject',:s,true)"),{'s':user})
                own=[1] if user=='fixture-a' else [2] if user=='fixture-b' else []
                for name in tables:
                    want=own+[3] if name in children+['findoc_documents','findoc_document_table_rows','data_findoc_vectors'] else own+[4] if name=='findoc_research_artifacts' else own
                    got=list(c.scalars(text(f'SELECT id FROM "{schema}"."{name}" ORDER BY id')))
                    assert got==want,(name,user,got,want)
                    results.append({'subject_alias':user or 'anonymous','table':name,'visible_ids':got})
            c.execute(text("SELECT set_config('findoc.subject','fixture-a',true)"))
            # Shared demo rows are read-only for every user (step 2b): no update, no delete.
            for name in ('findoc_documents','findoc_document_table_rows'):
                assert c.execute(text(f'UPDATE "{schema}"."{name}" SET id=98 WHERE id=3')).rowcount==0,(name,'demo row updated')
                assert c.execute(text(f'DELETE FROM "{schema}"."{name}" WHERE id=3')).rowcount==0,(name,'demo row deleted')
            write_cases=[]
            for name in tables:
                changed=c.execute(text(f'UPDATE "{schema}"."{name}" SET id=99 WHERE id=2'))
                assert changed.rowcount==0
                deleted=c.execute(text(f'DELETE FROM "{schema}"."{name}" WHERE id=2'))
                assert deleted.rowcount==0
                c.execute(text('SAVEPOINT rejected_write'));rejected=False
                try:c.execute(text(f'INSERT INTO "{schema}"."{name}" SELECT 99, '+
                    (f'"{direct[name]}"'+(', document_uid' if name in ('findoc_documents','findoc_document_table_rows') else '') if name in direct else
                     'document_uid'+(',chunk_uid' if name=='findoc_document_chunks' else '') if name in children else 'conversation_id' if name=='findoc_messages' else
                     'document_ids_json' if name=='findoc_research_artifacts' else 'metadata_,node_id')+
                    f' FROM "{schema}"."{name}" WHERE id=1'))
                except Exception:rejected=True
                finally:c.execute(text('ROLLBACK TO SAVEPOINT rejected_write'))
                # The insert above is owned and should work; test ownership rewrite separately.
                assert not rejected,(name,'owned insert unexpectedly denied')
                c.execute(text('SAVEPOINT foreign_write'));rejected=False
                column=direct.get(name) or ('document_uid' if name in children else 'conversation_id' if name=='findoc_messages' else 'document_ids_json' if name=='findoc_research_artifacts' else 'node_id')
                value="'fixture-b'" if name in direct else "'doc-2'" if name in children else '2' if name=='findoc_messages' else "'[\"doc-2\"]'::json" if name=='findoc_research_artifacts' else "'chunk-2'"
                try:c.execute(text(f'UPDATE "{schema}"."{name}" SET "{column}"={value} WHERE id=1'))
                except Exception:rejected=True
                finally:c.execute(text('ROLLBACK TO SAVEPOINT foreign_write'))
                assert rejected,(name,'foreign ownership rewrite accepted')
                write_cases.append({'table':name,'foreign_update_rows':0,'foreign_delete_rows':0,'owned_insert':'PASS','owner_rewrite_rejected':True})
            return {'postgresql_rls':'PASS','forced_tables':len(tables),'read_cases':results,'write_cases':write_cases,'probe_rolled_back':True}
        finally:tx.rollback()


if __name__=='__main__':
    result=verify();out=ROOT/'.findoc/security-capstone-20261101/rls-probe.json'
    out.parent.mkdir(parents=True,exist_ok=True);out.write_text(json.dumps(result,indent=2),encoding='utf-8');print(json.dumps(result))
