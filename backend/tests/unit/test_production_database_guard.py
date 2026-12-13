"""Production acceptance rejects owner logins and spoofable maintenance scope."""
from contextlib import nullcontext
from types import SimpleNamespace
import pytest
from app.db import production_guard as guard
from app.db.row_security import policy_statements


class Rows(list):
    def mappings(self):return self
    def one(self):return self[0]
    def all(self):return self


class Connection:
    dialect=SimpleNamespace(name='postgresql')
    def __init__(self,*,elevated=False,owner=False,schema_create=False,missing=False,gated=True):
        from app.core.settings import settings
        from app.db.row_security import policy_statements
        names={'findoc_documents','findoc_conversations','findoc_query_audit','findoc_handoffs','findoc_ingestion_jobs',
            'findoc_watchlist','findoc_fin_workspace_artifacts','findoc_board_runs','findoc_board_events','findoc_board_tools',
            'findoc_board_checkpoints','findoc_workspace_identities','portfolios','portfolio_holdings','asset_risk_logs',
            'market_indicators','investment_decisions','findoc_document_chunks','findoc_document_metrics',
            'findoc_document_segments','findoc_document_risks','findoc_document_quality','findoc_messages',
            'findoc_research_artifacts','data_'+settings.vector_table}
        self.names=names;self.elevated=elevated;self.owner=owner;self.schema_create=schema_create;self.missing=missing;self.gated=gated
    def execute(self,sql):
        sql=str(sql)
        if 'FROM pg_roles' in sql:
            return Rows([{'rolsuper':False,'rolbypassrls':False,'rolcreatedb':self.elevated,'rolcreaterole':False,'rolreplication':False}])
        if 'FROM pg_policies' in sql:
            return Rows([{'tablename':name,'qual':'pg_has_role owner' if self.gated else 'findoc.system',
                          'with_check':'pg_has_role owner' if self.gated else 'findoc.system'} for name in self.names])
        return Rows([{'relname':name,'relrowsecurity':True,'relforcerowsecurity':not(self.missing and name=='portfolios'),
                      'owner_privileges':self.owner} for name in self.names])
    def scalar(self,sql):return self.schema_create


def test_production_accepts_only_separated_non_owner_role_with_all_fences():
    result=guard.report(Connection())
    assert result['ready'] and result['expected_private_tables']==25


@pytest.mark.parametrize('kwargs',[
    {'elevated':True},{'owner':True},{'schema_create':True},{'missing':True},{'gated':False}])
def test_independent_privilege_or_policy_gap_blocks_production(kwargs):
    result=guard.report(Connection(**kwargs))
    assert not result['ready'] and result['blockers']


def test_production_startup_refuses_owner_even_with_forced_rls():
    engine=SimpleNamespace(connect=lambda:nullcontext(Connection(owner=True)))
    with pytest.raises(RuntimeError,match='owner_privileges'):guard.require_production_role(engine)


def test_maintenance_guc_is_not_sufficient_without_real_owner_role_privileges():
    statements=policy_statements(['findoc_documents','findoc_board_checkpoints','portfolios'])
    policies=[s for s in statements if s.startswith('CREATE POLICY')]
    assert policies and all('pg_has_role(current_user' in s and "'USAGE'" in s for s in policies)
    assert all('relowner FROM pg_class' in s and 'findoc.system' in s for s in policies)


class ProductionShaped(Connection):
    """Owner ran neon_setup.sql: 29 tables incl. findoc_user_memory, whose fence has NO maintenance exception
    (deparsed like Postgres: `(false OR (owner_sub = NULLIF(current_setting('findoc.subject'...)))`)."""
    def __init__(self, memory_qual=None, **kw):
        super().__init__(**kw)
        self.names = self.names | {'findoc_user_memory', 'findoc_document_table_rows', 'findoc_pinned_charts', 'findoc_metric_choices'}
        self.memory_qual = memory_qual or "(false OR (owner_sub = NULLIF(current_setting('findoc.subject'::text, true), ''::text)))"
    def execute(self, sql):
        rows = super().execute(sql)
        if 'FROM pg_policies' in str(sql):
            for row in rows:
                if row['tablename'] == 'findoc_user_memory':
                    row['qual'] = row['with_check'] = self.memory_qual
        return rows


def test_production_shaped_least_privilege_role_with_owner_only_memory_starts():
    result = guard.report(ProductionShaped())
    assert result['ready'], result['blockers']
    engine = SimpleNamespace(connect=lambda: nullcontext(ProductionShaped()))
    guard.require_production_role(engine)          # no RuntimeError


def test_an_ungated_maintenance_escape_on_memory_is_still_blocked():
    spoofable = "((COALESCE(current_setting('findoc.system'::text, true), 'off'::text) = 'on'::text) OR (owner_sub = x))"
    result = guard.report(ProductionShaped(memory_qual=spoofable))
    assert not result['ready'] and 'maintenance_scope_requires_database_owner_privileges' in result['blockers']


@pytest.mark.parametrize('kwargs', [{'elevated': True}, {'owner': True}, {'schema_create': True}, {'missing': True}])
def test_production_shaped_role_with_a_real_privilege_gap_is_still_blocked(kwargs):
    assert not guard.report(ProductionShaped(**kwargs))['ready']
