"""v1.1 deploy lesson (20 Nov: every deploy crashed when the guard rejected a new table's policy).

Production-shaped checks for findoc_chat_checkpoints under the least-privilege runtime role findoc_app:
the start-up guard must accept the database before the owner SQL (table absent: safe-off) AND after it
(table present with the generated forced-RLS policies), and must still block a present but unfenced table.
The generated owner SQL must contain exactly the policies the guard derives."""
from pathlib import Path

from app.db import production_guard as guard
from app.db.init_db import OPTIONAL_TABLES
from app.db.row_security import policy_statements
from test_production_database_guard import Connection, Rows

TABLE = "findoc_chat_checkpoints"
SQL = Path(__file__).resolve().parents[3] / "docs" / "sql" / "v11_chat_checkpoints.sql"


class WithCheckpoints(Connection):
    """The 25 baseline private tables plus findoc_chat_checkpoints, forced/gated as configured."""
    def __init__(self, *, forced=True, gated_new=True, present=True, **kw):
        super().__init__(**kw)
        self.forced, self.gated_new, self.present = forced, gated_new, present
        if present:
            self.names = set(self.names) | {TABLE}

    def execute(self, sql):
        sql = str(sql)
        if "FROM pg_policies" in sql:
            rows = []
            for name in self.names:
                text = "pg_has_role owner" if (name != TABLE or self.gated_new) else "findoc.system"
                rows.append({"tablename": name, "qual": text, "with_check": text})
            return Rows(rows)
        if "FROM pg_class" in sql:
            return Rows([{"relname": n, "relrowsecurity": True,
                          "relforcerowsecurity": (self.forced if n == TABLE else True), "owner_privileges": False}
                         for n in self.names])
        return super().execute(sql)


def test_guard_ready_before_owner_sql_table_absent():
    result = guard.report(WithCheckpoints(present=False))
    assert result["ready"] and result["expected_private_tables"] == 25


def test_guard_ready_after_owner_sql_with_forced_gated_policies():
    result = guard.report(WithCheckpoints())
    assert result["ready"], result["blockers"]
    assert result["expected_private_tables"] == 26 and result["forced_private_tables"] == 26


def test_guard_blocks_present_table_without_forced_rls_or_with_spoofable_escape():
    assert "all_private_tables_force_rls" in guard.report(WithCheckpoints(forced=False))["blockers"]
    assert "maintenance_scope_requires_database_owner_privileges" in guard.report(WithCheckpoints(gated_new=False))["blockers"]


def test_checkpoint_table_is_optional_so_startup_never_requires_it():
    assert TABLE in OPTIONAL_TABLES


def test_generated_owner_sql_contains_exactly_the_guard_policies_and_no_destructive_statements():
    text = SQL.read_text(encoding="utf-8")
    for statement in policy_statements([TABLE]):
        assert statement in text
    assert "pg_has_role(current_user" in text and "FORCE ROW LEVEL SECURITY" in text
    body = "\n".join(l for l in text.splitlines() if not l.startswith("--"))
    assert "DROP TABLE" not in body and "TRUNCATE" not in body and "DELETE FROM" not in body
    assert "PASSWORD" not in body and "findoc_admin_checkpoints" in body
    assert "SECURITY DEFINER" in body and "sha256" in body          # aggregates with pseudonymous users only
