"""Offline contract checks: no database imports, connections or network calls."""
import ast
import importlib.util
from pathlib import Path
import re

import pytest


ROOT = Path(__file__).resolve().parents[3]
SQL_PATH = ROOT / "database/roles/least_privilege.sql"
PLAN_PATH = ROOT / "scripts/maintenance/least_privilege_plan.py"


def sql_code():
    source = SQL_PATH.read_text(encoding="utf-8")
    source = re.sub(r"--[^\n]*|/\*.*?\*/", " ", source, flags=re.S)
    return re.sub(r"\s+", " ", source).upper()


def test_no_destructive_or_ownership_statements():
    # Privilege inspection strings (e.g. 'TRUNCATE,REFERENCES,TRIGGER')
    # are data, not executable maintenance statements.
    code = re.sub(r"'(?:''|[^'])*'", "''", sql_code())
    assert not re.search(r"\b(DROP|TRUNCATE)\b|\bOWNER\s+TO\b", code)
    # DELETE is permitted only as a DML privilege in a GRANT list.
    without_grants = re.sub(r"GRANT SELECT, INSERT, UPDATE, DELETE ON", "GRANT ON", code)
    assert not re.search(r"\bDELETE\b", without_grants)
    assert not re.search(r"\bPASSWORD\b", code)


@pytest.mark.parametrize("flag", [
    "NOSUPERUSER", "NOCREATEDB", "NOCREATEROLE", "NOREPLICATION", "NOBYPASSRLS", "NOINHERIT",
])
def test_runtime_flags(flag):
    statement = re.search(r"ALTER ROLE FINDOC_RUNTIME ([^;]+);", sql_code()).group(1)
    assert flag in statement.split()
    assert "LOGIN" in statement.split()


def test_schema_acl_and_role_separation():
    code = sql_code()
    assert "REVOKE CREATE ON SCHEMA PUBLIC FROM PUBLIC, FINDOC_RUNTIME;" in code
    assert not re.search(r"GRANT\s+FINDOC_MIGRATOR\b", code)
    assert "R.ROLNAME = 'FINDOC_RUNTIME'" in code
    assert "RAISE EXCEPTION" in code  # Fail closed for pre-existing memberships.
    assert "ALTER ROLE FINDOC_MIGRATOR NOLOGIN" in code


def test_existing_and_future_dml_grants():
    code = sql_code()
    for object_type, privileges in [
        ("TABLES", "SELECT, INSERT, UPDATE, DELETE"),
        ("SEQUENCES", "USAGE, SELECT"),
    ]:
        assert f"GRANT {privileges} ON ALL {object_type} IN SCHEMA PUBLIC TO FINDOC_RUNTIME;" in code
        assert (f"ALTER DEFAULT PRIVILEGES FOR ROLE FINDOC_MIGRATOR IN SCHEMA PUBLIC "
                f"GRANT {privileges} ON {object_type} TO FINDOC_RUNTIME;") in code
    assert "WITH GRANT OPTION" not in code


def test_transaction_and_do_block_terminators():
    code = sql_code()
    assert code.strip().startswith("BEGIN;")
    assert code.strip().endswith("COMMIT;")
    for tag in ("ROLES", "VERIFY"):
        assert f"END; ${tag}$;" in code


def test_plan_only_executes_fixed_read_only_statements():
    tree = ast.parse(PLAN_PATH.read_text(encoding="utf-8"))
    calls = [node for node in ast.walk(tree) if isinstance(node, ast.Call)
             and isinstance(node.func, ast.Attribute)
             and node.func.attr in {"execute", "exec_driver_sql", "executemany"}]
    assert len(calls) == 2
    for call in calls:
        assert call.func.attr == "execute"
        argument = call.args[0]
        assert isinstance(argument, ast.Call) and argument.func.id == "text"
        value = argument.args[0]
        assert ((isinstance(value, ast.Constant) and value.value == "SET TRANSACTION READ ONLY")
                or (isinstance(value, ast.Name) and value.id == "OWNED_TABLES_SQL"))
    query = next(node.value.value for node in tree.body if isinstance(node, ast.Assign)
                 and node.targets[0].id == "OWNED_TABLES_SQL")
    assert query.lstrip().startswith("SELECT")
    assert "current_user" in query
    assert not re.search(r"\b(ALTER|INSERT|UPDATE|DELETE|DROP|TRUNCATE)\b", query, re.I)
    assert ".commit(" not in PLAN_PATH.read_text(encoding="utf-8")


def test_plan_quotes_identifiers_without_running_main():
    spec = importlib.util.spec_from_file_location("least_privilege_plan", PLAN_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert module.ownership_statement('public', 'odd"; table') == (
        'ALTER TABLE "public"."odd""; table" OWNER TO "findoc_migrator";'
    )
