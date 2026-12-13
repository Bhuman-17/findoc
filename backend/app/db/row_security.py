"""Explicit, transactional RLS migration. Never modifies business rows/owners."""
from sqlalchemy import text,inspect

SUB="NULLIF(current_setting('findoc.subject',true),'')"
SYSTEM="COALESCE(current_setting('findoc.system',true),'off')='on'"


def policy_statements(tables, *, schema='public', vector_table='data_findoc_vectors'):
    if not schema.replace('_','').isalnum():raise ValueError('Invalid schema')
    q=lambda n:f'"{schema}"."{n}"'
    docs=q('findoc_documents');convs=q('findoc_conversations')
    rules={}
    for n,col in {'findoc_documents':'owner_sub','findoc_conversations':'user_sub',
        'findoc_query_audit':'user_sub','findoc_handoffs':'user_sub','findoc_ingestion_jobs':'user_sub',
        'findoc_watchlist':'user_sub','findoc_fin_workspace_artifacts':'owner_sub',
        'findoc_board_runs':'owner_sub','findoc_board_events':'owner_sub','findoc_board_tools':'owner_sub',
        'findoc_board_checkpoints':'owner_sub','findoc_workspace_identities':'auth_subject',
        'portfolios':'owner_sub','portfolio_holdings':'owner_sub','asset_risk_logs':'owner_sub',
        'market_indicators':'owner_sub','investment_decisions':'owner_sub','findoc_document_table_rows':'owner_sub','findoc_pinned_charts':'owner_sub','findoc_metric_choices':'owner_sub','findoc_user_memory':'owner_sub','findoc_chat_checkpoints':'owner_sub'}.items():
        own=f'{col}={SUB}'
        rules[n]=(f"({own} OR owner_sub='demo-public')" if n=='findoc_documents' else own,own)
    # Table rows (MASTER RUN 4 final run, step 2): shared rows are readable only when the PARENT document is a shared
    # demo document (never another user's upload, whatever the row's own label says); writes stay owner-only.
    tr=q('findoc_document_table_rows')
    rules['findoc_document_table_rows']=(
        f"(owner_sub={SUB} OR (owner_sub='demo-public' AND EXISTS (SELECT 1 FROM {docs} d "
        f"WHERE d.document_uid={tr}.document_uid AND d.owner_sub='demo-public')))", f'owner_sub={SUB}')
    for n in ('findoc_document_chunks','findoc_document_metrics','findoc_document_segments','findoc_document_risks','findoc_document_quality'):
        read=f'EXISTS (SELECT 1 FROM {docs} d WHERE d.document_uid={q(n)}.document_uid)'
        write=f'EXISTS (SELECT 1 FROM {docs} d WHERE d.document_uid={q(n)}.document_uid AND d.owner_sub={SUB})'
        rules[n]=(read,write)
    own=f'EXISTS (SELECT 1 FROM {convs} c WHERE c.id={q("findoc_messages")}.conversation_id AND c.user_sub={SUB})'
    rules['findoc_messages']=(own,own)
    own=(f"NOT EXISTS (SELECT 1 FROM json_array_elements_text(COALESCE(document_ids_json,'[]'::json)) AS x(uid) "
         f"WHERE NOT EXISTS (SELECT 1 FROM {docs} d WHERE d.document_uid=x.uid AND d.owner_sub={SUB}))")
    rules['findoc_research_artifacts']=(own,own+f' AND {SUB} IS NOT NULL')
    if vector_table.replace('_','').isalnum():
        read=f"EXISTS (SELECT 1 FROM {q('findoc_document_chunks')} ch JOIN {docs} d ON d.document_uid=ch.document_uid WHERE ch.chunk_uid={q(vector_table)}.node_id)"
        write=read[:-1]+f' AND d.owner_sub={SUB})'
        rules[vector_table]=(read,write)
    statements=[]
    for name,(read,write) in rules.items():
        if name not in tables:continue
        table=q(name)
        # A user-set custom GUC is not authority. Only a database identity that
        # actually inherits table-owner privileges may use maintenance scope.
        # Existing local owner connections remain compatible; a least-privilege
        # production API login cannot turn this on with SELECT set_config(...).
        system=(f"({SYSTEM} AND pg_has_role(current_user, "
                f"(SELECT relowner FROM pg_class WHERE oid='{table}'::regclass), 'USAGE'))")
        if name == 'findoc_user_memory':system = 'FALSE'  # no Admin/maintenance exception for private memory
        statements.extend([f'ALTER TABLE {table} ENABLE ROW LEVEL SECURITY',f'ALTER TABLE {table} FORCE ROW LEVEL SECURITY'])
        # Restrictive fence also constrains any older permissive policy.
        for suffix in ('fence','read','write'):
            statements.append(f'DROP POLICY IF EXISTS findoc_{suffix} ON {table}')
        statements.extend([f'CREATE POLICY findoc_fence ON {table} AS RESTRICTIVE USING ({system} OR ({read})) WITH CHECK ({system} OR ({write}))',
            f'CREATE POLICY findoc_read ON {table} FOR SELECT USING ({system} OR ({read}))',
            f'CREATE POLICY findoc_write ON {table} FOR ALL USING ({system} OR ({write})) WITH CHECK ({system} OR ({write}))'])
    return statements


def migrate(engine, *, schema='public'):
    from app.db.scope import database_scope
    from app.core.settings import settings
    with database_scope(system=True),engine.begin() as c:
        role=c.execute(text('SELECT rolsuper,rolbypassrls FROM pg_roles WHERE rolname=current_user')).one()
        if role.rolsuper or role.rolbypassrls:raise RuntimeError('RLS requires a non-bypass runtime role')
        c.execute(text("SET LOCAL lock_timeout='3000ms'"))
        tables=inspect(c).get_table_names(schema=schema)
        statements=policy_statements(tables,schema=schema,vector_table='data_'+settings.vector_table)
        for statement in statements:c.execute(text(statement))
        return {'statements':len(statements),'schema':schema,'forced_rls_tables':len(statements)//8}
