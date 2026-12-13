"""Read-only production privilege checks. No credentials or private rows returned."""
from sqlalchemy import text


def report(connection):
    if connection.dialect.name!='postgresql':
        return {'ready':False,'blockers':['Production requires PostgreSQL with forced RLS']}
    role=connection.execute(text('SELECT rolsuper,rolbypassrls,rolcreatedb,rolcreaterole,rolreplication FROM pg_roles WHERE rolname=current_user')).mappings().one()
    tables=connection.execute(text("""SELECT c.relname,c.relrowsecurity,c.relforcerowsecurity,
        pg_has_role(current_user,c.relowner,'USAGE') AS owner_privileges
        FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
        WHERE n.nspname='public' AND c.relkind='r'""")).mappings().all()
    policies=connection.execute(text("SELECT tablename,qual,with_check FROM pg_policies WHERE schemaname='public' AND policyname='findoc_fence'")).mappings().all()
    from app.db.row_security import policy_statements
    from app.core.settings import settings
    existing={r['relname'] for r in tables}
    # All rule-backed tables must exist, with forced restrictive policies.
    expected={s.split('"public"."',1)[1].split('"',1)[0] for s in policy_statements(
        existing|{'findoc_documents','findoc_conversations','findoc_query_audit','findoc_handoffs',
        'findoc_ingestion_jobs','findoc_watchlist','findoc_fin_workspace_artifacts','findoc_board_runs',
        'findoc_board_events','findoc_board_tools','findoc_board_checkpoints','findoc_workspace_identities',
        'portfolios','portfolio_holdings','asset_risk_logs','market_indicators','investment_decisions',
        'findoc_document_chunks','findoc_document_metrics','findoc_document_segments','findoc_document_risks',
        'findoc_document_quality','findoc_messages','findoc_research_artifacts','data_'+settings.vector_table},
        vector_table='data_'+settings.vector_table) if s.startswith('ALTER TABLE')}
    forced={r['relname'] for r in tables if r['relrowsecurity'] and r['relforcerowsecurity']}
    # A fence is maintenance-safe when its maintenance escape (the findoc.system setting) requires real owner
    # privileges (pg_has_role), or when it has no maintenance escape at all (private memory: system clause FALSE).
    # A fence that honours findoc.system without pg_has_role remains a blocker.
    def _maintenance_safe(expr):
        expr=str(expr or '')
        return 'pg_has_role' in expr or 'findoc.system' not in expr
    gated={r['tablename'] for r in policies if all(_maintenance_safe(r[k]) for k in ('qual','with_check'))}
    checks={
        'runtime_has_no_elevated_role_flags':not any(role.values()),
        'runtime_cannot_inherit_table_owner_privileges':not any(r['owner_privileges'] for r in tables),
        'runtime_cannot_create_schema_objects':not connection.scalar(text("SELECT has_schema_privilege(current_user,'public','CREATE')")),
        'all_private_tables_force_rls':expected<=forced,
        'maintenance_scope_requires_database_owner_privileges':expected<=gated,
    }
    return {'ready':all(checks.values()),'checks':checks,
            'blockers':[name for name,passed in checks.items() if not passed],
            'expected_private_tables':len(expected),'forced_private_tables':len(expected&forced),
            'role_gated_maintenance_tables':len(expected&gated),'owner_privilege_table_count':sum(bool(r['owner_privileges']) for r in tables),
            'elevated_role_flags':dict(role)}


def require_production_role(engine):
    with engine.connect() as connection:
        result=report(connection)
    if not result['ready']:
        raise RuntimeError('Production database privileges are not ready: '+', '.join(result['blockers']))
