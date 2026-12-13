"""MASTER RUN 4, 2.7: Q02 holdings data questions take the exact SQL lane; F02 general answers use minimal effort;
the Financial MCP gateway falls back to in-process for a loopback URL in production. Offline."""
from __future__ import annotations

import pytest

from app.core.settings import Settings, settings
from app.services import capstone_service as cap, mcp_service


@pytest.mark.parametrize("q", ["Count holdings exceeding 10% allocation.", "How many positions are above 7.5% of the portfolio?",
                               "List holdings over 12%", "Which holdings are > 9%?"])
def test_holdings_threshold_questions_are_table_queries(q):
    assert cap.holdings_query(q)


@pytest.mark.parametrize("q", ["Review my portfolio for gaps", "What is a holding company?", "Count the risks in this report",
                               "Should I put 10% in gold?", "Explain allocation above 10% rules"])
def test_other_questions_are_not(q):
    assert not cap.holdings_query(q)


def test_holdings_sql_is_parameterised_and_counts():
    sql, params = cap.sql_plan("Count holdings exceeding 10% allocation.", "auth0|test")
    assert "COUNT(*)" in sql and ":threshold" in sql and ":owner" in sql and "10" not in sql
    assert params["threshold"] == 10 and params["owner"] == "auth0|test"


def test_no_holdings_lane_without_owned_holdings():
    assert cap.owns_holdings(None) is False


def test_general_answers_default_to_minimal_effort():
    assert Settings.model_fields["chat_general_effort"].default == "minimal"


@pytest.mark.parametrize("url,env,expected", [("inprocess", "development", True), ("", "production", True),
                                              ("http://127.0.0.1:8010", "production", True), ("localhost:8010", "production", True),
                                              ("http://127.0.0.1:8010", "development", False),
                                              ("https://mcp.example.org", "production", False)])
def test_loopback_gateway_url_runs_in_process_in_production(monkeypatch, url, env, expected):
    monkeypatch.setattr(settings, "mcp_server_url", url)
    monkeypatch.setattr(settings, "app_env", env)
    assert mcp_service.in_process() is expected


def test_failed_probe_reason_is_secret_free(monkeypatch):
    import asyncio
    monkeypatch.setattr(settings, "mcp_enabled", True)
    monkeypatch.setattr(settings, "mcp_server_url", "http://127.0.0.1:9")
    monkeypatch.setattr(settings, "app_env", "development")
    st = asyncio.run(mcp_service.financial_mcp.status())
    assert st["gateway"] is False and st["error"] and "http://" not in st["error"] and st["mode"] == "separate gateway"
