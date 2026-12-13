"""v1.1 Phase 1 regressions from the owner's bug log (B-01, B-03, B-14, B-15, B-16). No model or network calls."""
from __future__ import annotations

from app.services import table_rows as tr

ORION_KPI = """## Key performance indicators
| Metric | FY2025 | FY2024 |
|---|---|---|
| Gross Margin (%) | 44 | 42 |
| Operating Margin (%) | 16 | 15 |
| Diluted EPS ($) | 5.18 | 4.40 |
"""
ASTER_SEGMENTS = """## Segment Performance (Rs crore)
| Segment | FY2025 Revenue | FY2024 Revenue |
|---|---|---|
| Packaged Snacks | 3,950 | 3,240 |
| Dairy | 2,870 | 2,610 |
| Beverages | 1,600 | 1,460 |
"""


def _rows(text, page=2):
    stored = tr.rows_for("DOC1", "auth0|alice", tr.extract_tables([{"page_number": page, "text": text, "content_type": "llamaparse_markdown"}]))
    return [{k: r[k] for k in tr.ALLOWED_COLUMNS} for r in stored]


# ---- B-03: share-of-revenue question never adds margins and EPS ----------------------------------------------

def test_b03_customer_share_question_does_not_rank_a_kpi_table():
    rows = _rows(ORION_KPI)
    assert tr.answer("What share of revenue comes from the top 5 customers?", rows) is None


def test_b03_mixed_unit_rows_are_never_ranked_together():
    rows = _rows(ORION_KPI)
    assert tr.answer("Rank these rows by FY2025", rows) is None


def test_b03_same_unit_segment_ranking_still_exact():
    res = tr.answer("Rank the segments by FY2025 revenue", _rows(ASTER_SEGMENTS))
    assert res and res["rows"][0]["label"] == "Packaged Snacks" and res["rows"][0]["value"] == 3950


# ---- B-14 / B-15: compare follow-ups and readable formulas ----------------------------------------------------

def _growth_history():
    return [{"role": "assistant", "payload": {"audit": {"financial_context": {
        "version": 1, "document_ids": ["a", "b"], "metric_ids": ["revenue_growth"], "years": [2024, 2025]}}}}]


DOCS = [{"id": "a", "company": "Aster Foods Limited"}, {"id": "b", "company": "Banyan Consumer Limited"}]


def test_b14_new_topic_followup_is_not_rewritten_to_previous_metric():
    from app.finance.context import resolve_followup
    assert resolve_followup("Which has the stronger balance sheet?", _growth_history(), DOCS) is None
    assert resolve_followup("Which one has better margins?", _growth_history(), DOCS) is None


def test_b14_same_metric_followup_still_inherits():
    from app.finance.context import resolve_followup
    out = resolve_followup("Which one grew faster?", _growth_history(), DOCS)
    assert out and out["context"]["metric_ids"] == ["revenue_growth"]


def test_b14_growth_only_table_is_used_only_when_nothing_else_is_asked():
    from app.services.orchestrator_service import growth_only
    ctx = {"metric_ids": ["revenue_growth"]}
    assert growth_only("Compare revenue growth", ctx)
    assert not growth_only("Compare revenue growth and margins", ctx)
    assert not growth_only("Compare revenue growth and the balance sheet", ctx)


def test_b15_formula_is_shown_in_crore_not_raw_rupees():
    from app.services.orchestrator_service import readable_formula
    text = readable_formula({"formula": "(61500000000.0 - 58200000000.0) / abs(58200000000.0) * 100", "unit": "%",
                             "currency_hint": "INR crore"})
    assert text == "(₹6,150 cr − ₹5,820 cr) ÷ |₹5,820 cr| × 100"
    usd = readable_formula({"formula": "(2525000000.0 - 2140000000.0) / abs(2140000000.0) * 100", "unit": "%", "currency_hint": "USD million"})
    assert "₹" not in usd and "2.52 bn" in usd
    assert "61500000000" not in text


# ---- B-16 / B-01: Board binding and routing ------------------------------------------------------------------

BOARD_DOCS = [{"document_id": "a1", "company": "Aster Foods Limited"},
              {"document_id": "b1", "company": "Banyan Consumer Limited"},
              {"document_id": "t1", "company": "Tata Consumer Products Limited"},
              {"document_id": "r1", "company": "Reliance Industries Limited"},
              *({"document_id": f"capstone-policy-0{i}", "company": "FinDoc educational policy"} for i in range(1, 8))]


def test_b16_unlisted_report_companies_bind_to_their_reports_without_a_model():
    from app.investment.request_binding import named_report_decision
    r = named_report_decision("I have ₹5 lakh and a moderate risk profile. Should I invest in Aster Foods or Banyan "
                              "Consumer? Use my uploaded reports.", BOARD_DOCS)
    assert r.investment and r.source_mode == "reports" and r.document_ids == ["a1", "b1"]
    assert r.risk_preference == "balanced" and not r.clarification


def test_b16_listed_companies_run_board_v2_with_reports_attached():
    from app.investment.request_binding import named_report_decision
    r = named_report_decision("I have ₹10 lakh, moderate risk, 5-year horizon. Should I put it in Tata Consumer, Reliance "
                              "or split? Use my uploaded reports and check the allocation against our investment policy.", BOARD_DOCS)
    prefs = r.market_preferences
    assert r.source_mode == "indian_market" and set(prefs.symbols) == {"TATACONSUM", "RELIANCE"}
    assert prefs.report_documents == {"TATACONSUM": "t1", "RELIANCE": "r1"}
    assert prefs.investment_amount == 1_000_000 and prefs.horizon_months == 60


def test_b16_policy_documents_are_never_companies_and_unrelated_questions_unbound():
    from app.investment.request_binding import named_report_decision, report_companies
    assert report_companies("check our policy", BOARD_DOCS) == []
    assert named_report_decision("What is the revenue of Aster in my report?", BOARD_DOCS) is None


def test_b16_model_report_ids_outside_the_authorized_list_are_replaced_not_fatal(monkeypatch):
    from app.investment import agents
    from app.investment.schemas import IntentResult
    monkeypatch.setattr(agents, "model_json", lambda *a, **k: IntentResult(investment=True, confidence=0.9, source_mode="reports",
                                                                          document_ids=["aster-report"]))
    from app.investment import request_binding
    monkeypatch.setattr(request_binding, "quick_intent", lambda q, d: None)
    monkeypatch.setattr(agents.settings, "financial_intelligence_enabled", False, raising=False)
    out = agents.classify("Evaluate Aster Foods for my portfolio", BOARD_DOCS)
    assert out.document_ids == ["a1"]


def test_b01_personal_decision_wins_over_policy_wording_but_firm_decisions_do_not():
    from app.chat.board_intent import personal_decision
    assert personal_decision("I have ₹10 lakh, moderate risk, 5-year horizon. Should I put it in Tata Consumer, Reliance or "
                             "split? Use my uploaded reports and check the allocation against our investment policy.")
    assert not personal_decision("Should we increase allocation to emerging markets under our investment policy?")
    assert not personal_decision("What does our investment policy say about single-issuer limits?")


# ---- B-12 / B-13: company boundary and answer leftovers ------------------------------------------------------

def test_b12_other_uploaded_company_absent_from_evidence_is_corrected():
    from app.services.orchestrator_service import company_boundary_fix
    answer = "Aster Foods Limited's net income fell 14.6% because Aster Foods raised advertising spend."
    fixed, replaced = company_boundary_fix(answer, "Banyan Consumer Limited", ["Aster Foods Limited", "Tata Consumer Products Limited"],
                                           "Banyan Consumer Limited Net profit 368 431 -14.6% advertising and packaging costs")
    assert "Aster" not in fixed and fixed.startswith("Banyan Consumer Limited's net income fell")
    assert replaced == ["Aster Foods Limited"]


def test_b12_company_named_in_the_evidence_is_left_alone():
    from app.services.orchestrator_service import company_boundary_fix
    answer = "Banyan lost share to Aster Foods in snacks."
    fixed, replaced = company_boundary_fix(answer, "Banyan Consumer Limited", ["Aster Foods Limited"],
                                           "Competition from Aster Foods in snacks")
    assert fixed == answer and replaced == []


def test_b13_leftovers_are_removed_and_lists_renumbered():
    from app.services.orchestrator_service import tidy_layout
    raw = ("Profit fell.\n\n1. Costs rose. [S1]\n3)\n(Derived; inputs E8, E4)\n3. Volumes fell. [S1]\n4. Debt rose. [S3]\n"
           "  \n \nManagement commentary:.\n")
    out = tidy_layout(raw)
    assert "3)" not in out and "(Derived" not in out and "commentary:." not in out
    assert "1. Costs rose." in out and "2. Volumes fell." in out and "3. Debt rose." in out
    assert "Management commentary." in out and "\n\n\n" not in out


# ---- B-11: the same file uploaded twice is not ingested twice -------------------------------------------------

def test_b11_duplicate_upload_points_to_existing_report(monkeypatch):
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    from sqlalchemy.pool import StaticPool
    from app.db.models import DocumentRecord, IngestionJob
    from app.services import ingestion_job_service as jobs
    engine = create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})
    for model in (DocumentRecord, IngestionJob):
        model.__table__.create(engine)
    sessions = sessionmaker(bind=engine, expire_on_commit=False)
    monkeypatch.setattr(jobs, "SessionLocal", sessions)
    first = jobs.create_ingestion_job(user_sub="alice", filename="Aster.pdf", stored_path="x")
    jobs.update_ingestion_job(first["job_id"], result={"content_sha256": "abc"})
    jobs.update_ingestion_job(first["job_id"], status="completed", result={"document_uid": "doc-aster"})   # worker result key
    assert jobs.get_ingestion_job(first["job_id"])["result"] == {"document_uid": "doc-aster", "content_sha256": "abc"}
    assert jobs.find_duplicate_upload("alice", "abc") is None            # report row not there yet
    with sessions() as db:
        db.add(DocumentRecord(document_uid="doc-aster", owner_sub="alice", filename="Aster.pdf", stored_path="x",
                              company_name="Aster Foods Limited", file_type="pdf"))
        db.commit()
    dup = jobs.find_duplicate_upload("alice", "abc")
    assert dup["document_id"] == "doc-aster"
    assert jobs.find_duplicate_upload("bob", "abc") is None               # never another user's report
    job = jobs.completed_duplicate_job(user_sub="alice", filename="Aster (1).pdf", duplicate=dup, content_sha256="abc")
    assert job["status"] == "completed" and job["result"]["duplicate"] and job["result"]["document_id"] == "doc-aster"
    assert job["message"].startswith("Already uploaded")


# ---- B-04 / B-05: chart and rank follow-ups on the previous table ----------------------------------------------

HIGHLIGHTS = """## Financial Highlights (Rs crore)
| Metric | FY2025<br/>Reported | 2024.00 | YoY % |
|---|---|---|---|
| Revenue from operations | 6,150 | 5,820 | 5.7 |
| EBITDA | 735 | 790 | -7.0 |
| Net profit | 368 | 431 | -14.6 |
"""


def test_b04_chart_uses_period_amounts_not_yoy_and_clean_labels():
    from app.skills import chart_builder
    spec = chart_builder.build("Show this as a chart", _rows(HIGHLIGHTS, page=1))
    names = [s["name"] for s in spec["series"]]
    assert all("YoY" not in n and "%" not in n for n in names)
    assert "FY2025 Reported" in names and "2024" in names and not any("<br" in n or "2024.00" in n for n in names)


def test_b05_rank_these_rows_binds_to_the_previous_table():
    from app.services.orchestrator_service import _previous_table_question
    history = [{"role": "user", "content": "segments"},
               {"role": "assistant", "content": "...", "payload": {"cards": [{"type": "exact", "table_title": "Segment Performance", "column": "FY2025 Revenue"}]}}]
    assert _previous_table_question("Rank these rows", history) == "Rank these rows (Segment Performance FY2025 Revenue)"
    assert _previous_table_question("What is the CEO's name?", history) == "What is the CEO's name?"
    from app.finance.context import resolve_followup
    hist = [{"role": "assistant", "payload": {"audit": {"financial_context": {"version": 1, "document_ids": ["a"], "metric_ids": ["revenue"], "years": [2025]}}}}]
    assert resolve_followup("Rank these rows", hist, [{"id": "a", "company": "Aster Foods Limited"}]) is None


def test_b03_sql_lane_does_not_answer_a_customer_share_question_with_total_revenue():
    from app.services.orchestrator_service import _sql_answers_question
    ev = [{"metric": "Total Revenue", "display_value": "$2,525.0M"}, {"metric": "Total Revenue", "display_value": "$2,140.0M"}]
    assert not _sql_answers_question("What percentage of revenue comes from the top 5 customers?", ev, "Total Revenue = $2,525.0M")
    assert _sql_answers_question("What was total revenue in FY2025?", ev, "Total Revenue = $2,525.0M")
    seg = [{"metric": "Segment revenue - Packaged Snacks", "display_value": "3,950"}]
    assert _sql_answers_question("What was segment revenue for Packaged Snacks?", seg, "3,950")


def test_short_followup_inherits_previous_report_scope_unless_something_is_selected():
    from app.services.orchestrator_service import _followup_document_scope as f
    hist = [{"role": "user", "content": "In my Tata report, who is the CEO?"},
            {"role": "assistant", "content": "Sunil D'Souza", "payload": {"audit": {"document_scope": "tata-q1", "scope_mode": "AUTO"}}}]
    assert f("and how many Starbucks stores?", hist, explicit=False, already=False) == ["tata-q1"]
    assert f("and how many Starbucks stores?", hist, explicit=True, already=False) == []
    assert f("What is SIP?", hist, explicit=False, already=False) == []
    assert f("and what about Reliance Industries?", hist, explicit=False, already=False) == []
    policy = [{"role": "assistant", "payload": {"audit": {"document_scope": ["capstone-policy-01"]}}}]
    assert f("and the limit for high-risk ones?", policy, explicit=False, already=False) == []


def test_b01_board_compliance_adds_policy_pack_issuer_limit_when_asked(monkeypatch):
    from app.investment.v2 import agents as v2
    from app.services import policy_rules
    monkeypatch.setattr(policy_rules, "reference_ref", lambda rule: {"policy_id": "capstone-policy-01", "page": 1,
                                                                     "title": "Investment Strategy & Portfolio Allocation Guide"})
    ctx = v2.Ctx(owner="o", run_id="r", request={"objective": "Check the allocation against our investment policy"},
                 symbols=["TATACONSUM", "RELIANCE"], names={}, sectors={}, amount=1e6, months=60, risk="balanced")
    mix = [{"symbol": "TATACONSUM", "label": "Tata Consumer", "pct": 43.2}, {"symbol": "RELIANCE", "label": "Reliance", "pct": 36.8},
           {"symbol": "CASH", "label": "Cash", "pct": 20.0}]
    out = v2.policy_pack_checks(ctx, mix)
    assert out and not out["passed"] and len(out["checks"]) == 2
    assert out["highlights"][0].startswith("✗ Tata Consumer 43.2% vs the 10% single-issuer limit") and "p.1" in out["highlights"][0]
    ctx.request = {"objective": "Should I put ₹10 lakh in Tata Consumer or Reliance?"}
    assert v2.policy_pack_checks(ctx, mix) is None


def test_structured_answer_states_the_reports_unit():
    from app.services.orchestrator_service import _sql_answer, SQLResult
    ev = [{"metric": "Total Revenue", "display_value": "8,420", "unit": "INR crore", "period": "FY2025"},
          {"metric": "Total Revenue", "display_value": "7,310", "unit": "INR crore", "period": "FY2024"}]
    text = _sql_answer(SQLResult("SELECT 1", [], ev))
    assert "8,420 (₹ crore)" in text and "7,310 (₹ crore)" in text     # v1.2 fix 4 label


def test_number_check_accepts_crore_display_of_a_raw_rupee_value():
    from app.services.guardrails import financial_guardrails as g
    assert g.verify_numbers("Revenue was ₹8,420 crore.", [{"raw_value": 84200000000.0}], [])["verified"]
    assert not g.verify_numbers("Revenue was ₹8,240 crore.", [{"raw_value": 84200000000.0}], [])["verified"]
