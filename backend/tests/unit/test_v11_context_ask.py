"""B-22: 'Ask about this' answers from the owner's own Compare / Portfolio result (no model for charts/what-if)."""
import pytest

from app.services import context_ask

PORTFOLIO = {"mix": {"by_holding": [{"label": "HDFC Bank", "pct": 23.4}, {"label": "Reliance Industries", "pct": 19.1},
                                    {"label": "Tata Consultancy Services", "pct": 17.7}, {"label": "Infosys", "pct": 14.6},
                                    {"label": "Tata Consumer Products", "pct": 12.6}, {"label": "ITC", "pct": 12.6}],
                     "by_sector": [{"label": "IT", "pct": 32.3}, {"label": "FMCG", "pct": 25.2}, {"label": "Banking", "pct": 23.4},
                                   {"label": "Energy", "pct": 19.1}]},
             "performance": {"risk_return": [{"label": "ITC", "kind": "holding", "vol_pct": 18.2},
                                             {"label": "Reliance Industries", "kind": "holding", "vol_pct": 24.9},
                                             {"label": "Your mix", "kind": "portfolio", "vol_pct": 15.0}]}}
COMPARE = {"scorecard": {"names": {"a": "Aster Foods Limited", "b": "Banyan Consumer Limited"}, "face_off": [
    {"key": "revenue_growth", "label": "Revenue growth", "unit": "%", "a": 15.2, "b": 5.7, "a_source": {"page": 1}, "b_source": {"page": 1}},
    {"key": "ebitda_margin", "label": "EBITDA margin", "unit": "%", "a": 14.0, "b": 12.0},
    {"key": "revenue", "label": "Revenue", "unit": "₹ cr", "a": 8420, "b": 6150}]}}


@pytest.fixture
def ctx(monkeypatch):
    store = {}
    monkeypatch.setattr(context_ask, "load", lambda owner, job_id=None, history_id=None: store.get((owner, job_id or history_id)))
    store[("alice", "p1")] = {"kind": "portfolio", "sections": PORTFOLIO}
    store[("alice", "c1")] = {"kind": "compare", "sections": COMPARE}
    from app.services import llm_service as llm
    monkeypatch.setattr(llm.llm_service, "complete", lambda *a, **k: (_ for _ in ()).throw(AssertionError("no model call expected")))
    return store


def test_sector_pie_from_the_check_up_flags_sector_limit(ctx):
    out = context_ask.answer("alice", "pie chart of my sector weights", job_id="p1")
    card = out["cards"][0]
    assert card["chart_type"] == "pie" and [r["label"] for r in card["rows"]] == ["IT", "FMCG", "Banking", "Energy"]
    assert "IT at 32.3%" in out["answer"] and "FMCG" in out["answer"] and not out["model_used"]


def test_what_if_sell_rescales_remaining_weights_in_code(ctx):
    out = context_ask.answer("alice", "What if I sell ITC?", job_id="p1")
    rows = {r["label"]: r["pct"] for r in out["cards"][0]["rows"]}
    assert "ITC" not in rows and abs(sum(rows.values()) - 100) < 0.05
    assert rows["HDFC Bank"] == round(23.4 / 87.4 * 100, 2) and "single-issuer" in out["answer"]


def test_riskiest_holding_uses_measured_volatility(ctx):
    out = context_ask.answer("alice", "Which holding is riskiest?", job_id="p1")
    assert out["answer"].startswith("Reliance Industries is the riskiest") and "24.9%" in out["answer"]


def test_compare_chart_keeps_one_unit_and_sources(ctx):
    out = context_ask.answer("alice", "show margins as a chart", job_id="c1")
    card = out["cards"][0]
    assert [r["label"] for r in card["rows"]] == ["EBITDA margin"] and card["series"][0]["name"] == "Aster Foods Limited"
    mixed = context_ask.answer("alice", "chart everything", job_id="c1")["cards"][0]
    assert {r["label"] for r in mixed["rows"]} == {"Revenue growth", "EBITDA margin"}      # % only, not % with ₹ cr


def test_other_users_result_is_not_available(ctx):
    out = context_ask.answer("bob", "pie chart of my sector weights", job_id="p1")
    assert not out["ok"] and not out["cards"]


def test_open_question_uses_the_model_but_drops_numbers_not_in_the_result(ctx, monkeypatch):
    from app.services import llm_service as llm
    monkeypatch.setattr(llm.llm_service, "complete", lambda *a, **k: "Aster grew faster at 15.2%. Its share price is ₹912.")
    out = context_ask.answer("alice", "Why did Aster grow faster?", job_id="c1")
    assert out["model_used"] and "15.2%" in out["answer"] and "912" not in out["answer"]


def test_what_if_uses_the_portfolios_own_issuer_limit_and_handles_last_holding(ctx):
    ctx[("alice", "p2")] = {"kind": "portfolio", "sections": {**PORTFOLIO, "policy": {"limit_pct": 5.0}}}
    out = context_ask.answer("alice", "What if I sell ITC?", job_id="p2")
    assert "5% single-issuer limit" in out["answer"]
    ctx[("alice", "p3")] = {"kind": "portfolio", "sections": {"mix": {"by_holding": [{"label": "ITC", "pct": 100.0}]}}}
    assert "only holding" in context_ask.answer("alice", "What if I sell ITC?", job_id="p3")["answer"]


def test_saved_history_item_is_loaded_from_its_sections(monkeypatch):
    from app.services import page_history, page_jobs
    monkeypatch.setattr(page_jobs, "get", lambda job_id, owner: None)
    monkeypatch.setattr(page_history, "get", lambda owner, uid: {"kind": "portfolio", "result": {"sections": PORTFOLIO, "errors": {}}}
                        if (owner, uid) == ("alice", "h1") else None)
    ctx = context_ask.load("alice", history_id="h1")
    assert ctx["kind"] == "portfolio" and "mix" in ctx["sections"]
    assert context_ask.load("bob", history_id="h1") is None
