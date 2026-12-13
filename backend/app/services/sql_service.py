from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any, Optional

import sqlglot
from sqlalchemy import inspect, text

from app.core.settings import settings
from app.db.session import engine
from app.services.llm_service import llm_service
from app.services.performance import timed

logger = logging.getLogger(__name__)

from app.services.sql_validation import ALLOWED_TABLES, ALLOWED_SQL_FUNCTIONS, validate_select_sql

METRIC_ALIASES = {
    "revenue": "Total Revenue",
    "total revenue": "Total Revenue",
    "sales": "Total Revenue",
    "gross profit": "Gross Profit",
    "operating income": "Operating Income",
    "operating profit": "Operating Income",
    "net income": "Net Income",
    "profit": "Net Income",
    "cost of revenue": "Cost of Revenue",
    "r&d": "Research & Development",
    "research and development": "Research & Development",
    "cash": "Cash and Cash Equivalents",
    "cash and cash equivalents": "Cash and Cash Equivalents",
}

RATIO_ALIASES = {
    "gross margin": "Gross Margin",
    "operating margin": "Operating Margin",
    "net margin": "Net Profit Margin",
    "net profit margin": "Net Profit Margin",
    "current ratio": "Current Ratio",
    "quick ratio": "Quick Ratio",
    "debt to equity": "Debt to Equity Ratio",
    "debt-to-equity": "Debt to Equity Ratio",
    "roa": "Return on Assets (ROA)",
    "return on assets": "Return on Assets (ROA)",
    "roe": "Return on Equity (ROE)",
    "return on equity": "Return on Equity (ROE)",
    "asset turnover": "Asset Turnover",
    "inventory turnover": "Inventory Turnover",
    "interest coverage": "Interest Coverage Ratio",
}

RATIO_FORMULAS = {
    "Gross Margin": "Gross Profit / Revenue × 100",
    "Operating Margin": "Operating Income / Revenue × 100",
    "Net Profit Margin": "Net Income / Revenue × 100",
    "Return on Assets (ROA)": "Net Income / Total Assets × 100",
    "Return on Equity (ROE)": "Net Income / Shareholders' Equity × 100",
    "Current Ratio": "Current Assets / Current Liabilities",
    "Quick Ratio": "(Cash + Accounts Receivable) / Current Liabilities",
    "Debt to Equity Ratio": "Debt / Shareholders' Equity",
    "Interest Coverage Ratio": "Operating Income / Interest Expense",
    "Asset Turnover": "Revenue / Total Assets",
    "Inventory Turnover": "Cost of Revenue / Inventory",
}


@dataclass
class SQLResult:
    sql: str
    rows: list[dict[str, Any]]
    evidence: list[dict[str, Any]]
    deterministic: bool = True
    limitations: list[str] = field(default_factory=list)


def _jsonable(value: Any) -> Any:
    if isinstance(value, Decimal):
        return float(value)
    return value


def _years(query: str) -> list[int]:
    return sorted({int(y) for y in re.findall(r"\b(20\d{2})\b", query)})


def _money(value: float) -> str:
    av = abs(value)
    if av >= 1_000_000_000:
        return f"${value / 1_000_000_000:.3f}B"
    if av >= 1_000_000:
        return f"${value / 1_000_000:.1f}M"
    return f"${value:,.2f}"


def _metric_from_query(query: str) -> Optional[str]:
    q = query.lower()
    for alias in sorted(METRIC_ALIASES, key=len, reverse=True):
        if alias in q:
            return METRIC_ALIASES[alias]
    return None


def _ratio_from_query(query: str) -> Optional[str]:
    q = query.lower()
    for alias in sorted(RATIO_ALIASES, key=len, reverse=True):
        if alias in q:
            return RATIO_ALIASES[alias]
    return None


class FinancialSQLService:
    """NL-to-SQL over the demo financial tables. The LlamaIndex engine (and its heavy imports) is built
    on first use, not at import time: it cost memory on the 512 MB Render plan and logged "tables not
    found" at startup when the demo tables are absent (2026-11-12). Missing tables -> deterministic SQL
    and the safe Azure fallback only."""

    _RETRY_S = 600.0

    def __init__(self) -> None:
        self.sql_database = None
        self._engine = None
        self._engine_failed_at: float | None = None
        import threading
        self._engine_lock = threading.Lock()

    @property
    def nl_sql_engine(self):
        if self._engine is not None:
            return self._engine
        import time
        if self._engine_failed_at and time.monotonic() - self._engine_failed_at < self._RETRY_S:
            return None
        with self._engine_lock:
            if self._engine is None:
                self._engine = self._build_engine()
                if self._engine is None:
                    self._engine_failed_at = time.monotonic()
        return self._engine

    @nl_sql_engine.setter
    def nl_sql_engine(self, value) -> None:
        self._engine = value

    def _missing_tables(self) -> list[str]:
        from sqlalchemy import inspect
        try:
            present = set(inspect(engine).get_table_names())
        except Exception:
            return sorted(ALLOWED_TABLES)
        return sorted(t for t in ALLOWED_TABLES if t not in present)

    def _build_engine(self):
        missing = self._missing_tables()
        if missing:
            logger.info("NL-SQL demo tables not present (%d missing); deterministic SQL and fallback stay active", len(missing))
            return None
        try:
            from llama_index.core import SQLDatabase, Settings as LlamaSettings
            from llama_index.core.query_engine import NLSQLTableQueryEngine
            from app.core.model_provider import llama_chat, llama_embeddings
            self.sql_database = SQLDatabase(engine, include_tables=sorted(ALLOWED_TABLES))
            llm = llama_chat()
            azure_embed = llama_embeddings()
            # Explicit selected-provider defaults prevent implicit credential discovery.
            LlamaSettings.llm = llm
            LlamaSettings.embed_model = azure_embed
            return NLSQLTableQueryEngine(
                sql_database=self.sql_database,
                tables=sorted(ALLOWED_TABLES),
                llm=llm,
                synthesize_response=False,
            )
        except Exception as exc:
            logger.warning("LlamaIndex NLSQLTableQueryEngine unavailable; safe Azure NL2SQL fallback remains active: %s", type(exc).__name__)
            return None

    def _run(self, sql: str, params: Optional[dict] = None) -> list[dict[str, Any]]:
        safe = validate_select_sql(sql)
        bounded = f"SELECT * FROM ({safe}) AS findoc_safe_q LIMIT 500"
        with engine.begin() as conn:
            conn.execute(text("SET TRANSACTION READ ONLY"))
            conn.execute(text("SET LOCAL statement_timeout = '5000ms'"))
            result = conn.execute(text(bounded), params or {})
            return [{k: _jsonable(v) for k, v in row._mapping.items()} for row in result]

    def deterministic(self, query: str, company: str = "TechVision Corporation", fiscal_year: Optional[int] = None) -> Optional[SQLResult]:
        q = query.lower()
        years = _years(query)
        if fiscal_year and fiscal_year not in years:
            years.append(fiscal_year)

        ratio = _ratio_from_query(query)
        if ratio:
            target_years = years or [2024]
            sql = """
                SELECT fs.fiscal_year, fr.ratio_name, fr.ratio_value,
                       fr.industry_benchmark, fr.ratio_category
                FROM financial_ratios fr
                JOIN financial_statements fs ON fs.statement_id = fr.statement_id
                WHERE fs.company_name = :company
                  AND fr.ratio_name = :ratio
                  AND fs.fiscal_year = ANY(:years)
                ORDER BY fs.fiscal_year
            """
            rows = self._run(sql, {"company": company, "ratio": ratio, "years": target_years})
            evidence = [{
                "metric": row["ratio_name"],
                "raw_value": float(row["ratio_value"]),
                "display_value": f"{float(row['ratio_value']):.2f}" + ("%" if "Margin" in row["ratio_name"] or "Return" in row["ratio_name"] else ""),
                "unit": "%" if "Margin" in row["ratio_name"] or "Return" in row["ratio_name"] else "ratio",
                "period": f"FY{row['fiscal_year']}",
                "source_type": "SQL",
                "source": "financial_ratios",
                "formula": RATIO_FORMULAS.get(row["ratio_name"]),
                "inputs": [],
            } for row in rows]
            return SQLResult(sql=sql.strip(), rows=rows, evidence=evidence)

        if any(term in q for term in ("total assets", "total liabilities", "total equity", "shareholders equity", "balance sheet")):
            year = (years or [2024])[-1]
            sql = """
                SELECT fs.fiscal_year,
                    SUM(CASE WHEN b.is_debit THEN b.amount_usd ELSE 0 END) AS total_assets,
                    SUM(CASE WHEN NOT b.is_debit AND b.account_category <> 'Shareholders Equity' THEN b.amount_usd ELSE 0 END) AS total_liabilities,
                    SUM(CASE WHEN b.account_category = 'Shareholders Equity' THEN b.amount_usd ELSE 0 END) AS total_equity
                FROM financial_statements fs
                JOIN balance_sheet_items b ON b.statement_id = fs.statement_id
                WHERE fs.company_name=:company AND fs.fiscal_year=:year
                  AND fs.statement_type='Balance Sheet'
                GROUP BY fs.fiscal_year
            """
            rows = self._run(sql, {"company": company, "year": year})
            evidence: list[dict[str, Any]] = []
            for row in rows:
                for key, label in (("total_assets", "Total Assets"), ("total_liabilities", "Total Liabilities"), ("total_equity", "Total Equity")):
                    val = float(row[key])
                    evidence.append({
                        "metric": label,
                        "raw_value": val,
                        "display_value": _money(val),
                        "unit": "USD",
                        "period": f"FY{year}",
                        "source_type": "SQL",
                        "source": "balance_sheet_items",
                        "formula": "SUM(balance-sheet line items by category)",
                        "inputs": [],
                    })
            return SQLResult(sql=sql.strip(), rows=rows, evidence=evidence)

        metric = _metric_from_query(query)
        if metric == "Cash and Cash Equivalents":
            year = (years or [2024])[-1]
            sql = """
                SELECT fs.fiscal_year, b.account_name, b.amount_usd
                FROM balance_sheet_items b
                JOIN financial_statements fs ON fs.statement_id = b.statement_id
                WHERE fs.company_name=:company AND fs.fiscal_year=:year
                  AND b.account_name='Cash and Cash Equivalents'
            """
            rows = self._run(sql, {"company": company, "year": year})
            evidence = [{
                "metric": r["account_name"],
                "raw_value": float(r["amount_usd"]),
                "display_value": _money(float(r["amount_usd"])),
                "unit": "USD",
                "period": f"FY{r['fiscal_year']}",
                "source_type": "SQL",
                "source": "balance_sheet_items",
                "formula": None,
                "inputs": [],
            } for r in rows]
            return SQLResult(sql=sql.strip(), rows=rows, evidence=evidence)

        if metric:
            target_years = years or [2024]
            if any(x in q for x in ("last three", "three year", "3 year")):
                target_years = [2022, 2023, 2024]
            sql = """
                SELECT fs.fiscal_year, i.line_item_name, i.amount_usd,
                       i.percentage_of_revenue, i.notes
                FROM income_statement_line_items i
                JOIN financial_statements fs ON fs.statement_id = i.statement_id
                WHERE fs.company_name=:company AND fs.fiscal_quarter IS NULL
                  AND fs.statement_type='Income Statement'
                  AND i.line_item_name=:metric
                  AND fs.fiscal_year = ANY(:years)
                ORDER BY fs.fiscal_year
            """
            rows = self._run(sql, {"company": company, "metric": metric, "years": target_years})
            evidence = []
            for row in rows:
                val = float(row["amount_usd"])
                evidence.append({
                    "metric": metric,
                    "raw_value": val,
                    "display_value": _money(val),
                    "unit": "USD",
                    "period": f"FY{row['fiscal_year']}",
                    "source_type": "SQL",
                    "source": "income_statement_line_items",
                    "formula": None,
                    "inputs": [],
                })
            if any(x in q for x in ("growth", "increase", "change")) and len(rows) >= 2:
                a, b = rows[-2], rows[-1]
                old, new = float(a["amount_usd"]), float(b["amount_usd"])
                if old:
                    growth = (new - old) / old * 100
                    evidence.append({
                        "metric": f"{metric} Growth",
                        "raw_value": growth,
                        "display_value": f"{growth:.2f}%",
                        "unit": "%",
                        "period": f"FY{a['fiscal_year']}→FY{b['fiscal_year']}",
                        "source_type": "CALCULATION",
                        "source": "Deterministic financial calculator",
                        "formula": "(new - old) / old × 100",
                        "inputs": [f"FY{a['fiscal_year']} {metric}={old}", f"FY{b['fiscal_year']} {metric}={new}"],
                    })
            return SQLResult(sql=sql.strip(), rows=rows, evidence=evidence)

        if "segment" in q or "cloud" in q or "enterprise" in q or "ai solutions" in q:
            target_years = years or [2024]
            segment = None
            for name in ("Cloud Services", "Enterprise Software", "AI Solutions"):
                if name.lower() in q:
                    segment = name
                    break
            sql = """
                SELECT fiscal_year, fiscal_quarter, segment_name,
                       revenue_usd, yoy_growth_percent, segment_margin_percent
                FROM quarterly_revenue_breakdown
                WHERE company_name=:company AND fiscal_year = ANY(:years)
                  AND (:segment IS NULL OR segment_name=:segment)
                ORDER BY fiscal_year, fiscal_quarter, segment_name
            """
            rows = self._run(sql, {"company": company, "years": target_years, "segment": segment})
            evidence = [{
                "metric": f"{r['segment_name']} Revenue",
                "raw_value": float(r["revenue_usd"]),
                "display_value": _money(float(r["revenue_usd"])),
                "unit": "USD",
                "period": f"FY{r['fiscal_year']} Q{r['fiscal_quarter']}",
                "source_type": "SQL",
                "source": "quarterly_revenue_breakdown",
                "formula": None,
                "inputs": [],
            } for r in rows]
            return SQLResult(sql=sql.strip(), rows=rows, evidence=evidence)

        return None

    def _llamaindex_nl_sql(self, query: str) -> str | None:
        if self.nl_sql_engine is None:
            return None
        try:
            response = self.nl_sql_engine.query(query)
            metadata = getattr(response, "metadata", {}) or {}
            sql = metadata.get("sql_query") or metadata.get("sql")
            return str(sql).strip() if sql else None
        except Exception as exc:
            from app.services.provider_health import propagate
            propagate(exc,"nl2sql")
            logger.warning("LlamaIndex NL2SQL generation failed: %s", type(exc).__name__)
            return None

    def _azure_nl_sql(self, query: str) -> str:
        inspector = inspect(engine)
        schema = []
        for table in sorted(ALLOWED_TABLES):
            cols = inspector.get_columns(table)
            schema.append(f"{table}({', '.join(c['name'] for c in cols)})")
        system = """You generate exactly one read-only PostgreSQL SELECT query for a financial analytics database.
Return JSON with exactly one key named sql. Never use INSERT, UPDATE, DELETE, CREATE, ALTER, DROP, TRUNCATE, COPY, GRANT or REVOKE.
Use only the supplied tables. Include company/year filters when the question specifies them. Do not use markdown fences."""
        payload = llm_service.json(system, f"Schema:\n{chr(10).join(schema)}\n\nQuestion: {query}")
        return str(payload.get("sql", ""))

    def nl_sql(self, query: str) -> SQLResult:
        # First use the exact Course S7 LlamaIndex NLSQLTableQueryEngine pattern.
        generated = self._llamaindex_nl_sql(query) or self._azure_nl_sql(query)
        sql = validate_select_sql(generated)
        rows = self._run(sql)
        return SQLResult(
            sql=sql,
            rows=rows,
            evidence=[{
                "metric": "NL2SQL query result",
                "display_value": json.dumps(rows[:10], default=str),
                "raw_value": None,
                "unit": None,
                "period": None,
                "source_type": "SQL",
                "source": "LlamaIndex NLSQLTableQueryEngine / read-only PostgreSQL",
                "formula": None,
                "inputs": [],
            }],
            deterministic=False,
        )

    @timed('sql_total')
    def query(self, query: str, company: str = "TechVision Corporation", fiscal_year: Optional[int] = None) -> SQLResult:
        result = self.deterministic(query, company, fiscal_year)
        if result is not None and result.rows:
            return result
        return self.nl_sql(query)


financial_sql = FinancialSQLService()
