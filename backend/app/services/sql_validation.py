"""Read-only AST/table/function SQL boundary without model/provider initialization.

Compatibility exports remain in sql_service; bounded local tools import this
module directly to avoid constructing the general LlamaIndex NL2SQL service.
"""
import re
import sqlglot
from app.services.performance import timed

# Exactly the six structured tables supplied in the capstone SQL dataset.
ALLOWED_TABLES = {
    "financial_statements",
    "income_statement_line_items",
    "balance_sheet_items",
    "financial_ratios",
    "quarterly_revenue_breakdown",
    "risk_disclosures",
}

ALLOWED_SQL_FUNCTIONS = {
    "SUM", "AVG", "MIN", "MAX", "COUNT", "ROUND", "COALESCE", "NULLIF", "ABS",
    "CAST", "LOWER", "UPPER", "DATE_PART", "EXTRACT", "GREATEST", "LEAST",
}

@timed('validation_sql')
def validate_select_sql(sql: str, *, allowed_tables=None) -> str:
    """Course S7 safety: parse generated SQL and allow only read-only SELECTs over allowlisted tables."""
    cleaned = sql.strip().rstrip(";")
    if not cleaned:
        raise ValueError("Generated SQL is empty")
    if ";" in cleaned:
        raise ValueError("Multiple SQL statements are not allowed")
    parse_candidate = re.sub(r":[A-Za-z_][A-Za-z0-9_]*", "NULL", cleaned)
    try:
        parsed = sqlglot.parse_one(parse_candidate, read="postgres")
    except Exception as exc:
        raise ValueError(f"Invalid SQL: {exc}") from exc
    if parsed.key.upper() not in {"SELECT", "UNION", "WITH"}:
        raise ValueError("Only read-only SELECT statements are allowed")
    banned_nodes = (
        sqlglot.exp.Insert, sqlglot.exp.Update, sqlglot.exp.Delete, sqlglot.exp.Drop,
        sqlglot.exp.Create, sqlglot.exp.Alter, sqlglot.exp.Command, sqlglot.exp.Into,
    )
    if any(parsed.find(node) is not None for node in banned_nodes):
        raise ValueError("Write/DDL SQL is blocked")
    table_names = {t.name for t in parsed.find_all(sqlglot.exp.Table)}
    if not table_names:
        raise ValueError("Table-less SQL is not permitted in FinDoc NL2SQL")
    unknown = {t for t in table_names if t not in (ALLOWED_TABLES if allowed_tables is None else allowed_tables)}
    if unknown:
        raise ValueError(f"SQL references non-allowlisted tables: {sorted(unknown)}")
    for func in parsed.find_all(sqlglot.exp.Func):
        if isinstance(func,(sqlglot.exp.And,sqlglot.exp.Or,sqlglot.exp.Not)):
            continue  # Boolean AST operators, not callable database functions.
        name = (func.name if isinstance(func, sqlglot.exp.Anonymous) else func.sql_name()).upper()
        if name and name not in ALLOWED_SQL_FUNCTIONS:
            raise ValueError(f"SQL function {name} is not allowed")
    return cleaned


