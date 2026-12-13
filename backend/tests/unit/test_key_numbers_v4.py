"""MASTER RUN 4, 3.2: dynamic key numbers (found / not in this document / chosen), suggested questions from tables,
policy limits strictest first with what they mean. Offline."""
from __future__ import annotations

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.services import key_numbers as kn, table_rows as tr
from tests.unit.test_table_rows import PAGES, _rows


def _db(monkeypatch):
    from app.db import init_db
    from app.db.base import Base
    from app.db.models import DocumentMetric, DocumentTableRow, MetricChoice
    engine = create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine, tables=[DocumentMetric.__table__, DocumentTableRow.__table__, MetricChoice.__table__])
    monkeypatch.setattr(init_db, "table_available", lambda n: True)
    S = sessionmaker(bind=engine, expire_on_commit=False)
    with S() as db:
        db.add_all([DocumentMetric(document_uid="DOC1", company_name="A", fiscal_year=2026, metric_name="Revenue from operations", raw_value=5349, unit="₹ cr", source_page=4),
                    DocumentMetric(document_uid="DOC1", company_name="A", fiscal_year=2025, metric_name="Revenue", raw_value=4892, unit="₹ cr", source_page=4),
                    DocumentMetric(document_uid="DOC1", company_name="A", fiscal_year=2026, metric_name="EBITDA", raw_value=730, unit="₹ cr", source_page=4)])
        tr.store(db, "DOC1", "auth0|test", PAGES)
        db.commit()
    return S


def test_found_not_in_document_and_chosen(monkeypatch):
    S = _db(monkeypatch)
    with S() as db:
        out = kn.key_numbers(db, "auth0|test", "DOC1", ["India foods", "Dividend per share"])
    found = {k["name"]: k for k in out["found"]}
    assert found["Revenue"]["value"] == 5349 and found["Revenue"]["page"] == 4 and found["Revenue"]["change"]["value"] == round((5349 / 4892 - 1) * 100, 1)
    assert found["EBITDA"]["value"] == 730 and "change" not in found["EBITDA"]
    assert "Net profit" in out["not_in_document"] and "Revenue" not in out["not_in_document"]
    chosen = {c["name"]: c for c in out["chosen"]}
    assert chosen["India foods"]["value"] == 1450 and chosen["India foods"]["page"] == 6 and chosen["India foods"]["prior"] == 1200
    assert chosen["Dividend per share"]["not_in_document"] is True and chosen["Dividend per share"]["value"] is None
    assert "India foods" in out["available_metrics"]


def test_other_users_do_not_see_these_rows(monkeypatch):
    S = _db(monkeypatch)
    with S() as db:
        out = kn.key_numbers(db, "auth0|user", "DOC1", ["India foods"])
    assert out["chosen"][0].get("not_in_document") is True


def test_suggested_questions_come_from_the_tables():
    qs = kn.suggested_questions(_rows())
    assert any(q.startswith("Rank the segments in Segment revenue by Q1 FY27") for q in qs)
    assert any("grew fastest" in q for q in qs) and any(q.startswith("Show a chart of") for q in qs)
    assert all(tr.asks_exact(q) or "chart" in q for q in qs)              # each one goes to an exact lane


def test_limits_are_sorted_strictest_first_with_meaning():
    items = [{"text": "No single asset class may exceed 40% of total portfolio value.", "page": 1},
             {"text": "Exposure to any single issuer must not exceed 10% of portfolio (5% for High Risk portfolios).", "page": 1},
             {"text": "At least 20% of portfolio value must be liquidatable within 1 business day.", "page": 2},
             {"text": "A minimum of 3 distinct geographic regions must be represented.", "page": 1},
             {"text": "Alternatives are capped at 15% of total portfolio value.", "page": 1}]
    out = kn.sorted_limits(items)
    assert [x["value"] for x in out if x["kind"] == "maximum"] == [5.0, 15.0, 40.0]
    assert out[0]["meaning"].startswith("Do not go above 5%") and "10%" in out[0]["meaning"]
    floor = next(x for x in out if x["kind"] == "minimum")
    assert floor["value"] == 20.0 and floor["meaning"].startswith("Keep at least 20%")
    assert out[-1]["kind"] == "rule" and [x["rank"] for x in out] == [1, 2, 3, 4, 5]
    assert kn.asks_sorted_limits("List the limits from strictest to loosest") and not kn.asks_sorted_limits("What is the EBITDA margin?")


def test_policy_lane_quotes_pages(monkeypatch):
    from app.services import orchestrator_service as orch, policy_summary
    class Doc:
        filename = "01_Policy.pdf"; document_uid = "capstone-policy-01"; company_name = "x"
    class FakeDB:
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def scalar(self, stmt): return Doc()
    monkeypatch.setattr(orch, "SessionLocal", lambda: FakeDB())
    monkeypatch.setattr(policy_summary, "summarize", lambda uid: {"limits_sorted": kn.sorted_limits(
        [{"text": "Single issuer must not exceed 10% of portfolio (5% for High Risk).", "page": 1},
         {"text": "Illiquid assets are capped at 10%.", "page": 2}])})
    built = orch._policy_limits_answer("capstone-policy-01")
    assert built["cards"][0]["marker"].startswith("QUOTED") and [c["page_number"] for c in built["citations"]] == [1, 2]
    assert built["answer"].splitlines()[2].startswith("1. Single issuer") and "[S1]" in built["answer"]


def test_a_users_own_policy_upload_is_a_policy():
    from types import SimpleNamespace as D
    from app.services.policy_summary import is_policy
    assert is_policy(D(document_uid="x", company_name="Northwind", filename="Northwind_Investment_Policy.pdf"))
    assert is_policy(D(document_uid="x", company_name="", filename="Risk guidelines 2026.pdf"))
    assert not is_policy(D(document_uid="x", company_name="Northwind", filename="Northwind_Foods_Q2_FY27_results.pdf"))
    assert not is_policy(D(document_uid="x", company_name="", filename="Dividend policy - annual report.pdf"))
    assert is_policy(D(document_uid="capstone-policy-01", company_name="", filename="01.pdf"))


def test_quarterly_figures_pick_the_latest_quarter_and_compare_the_same_quarter(monkeypatch):
    items = [{"name": "Revenue", "raw": "Total Revenue", "value": v, "unit": "INR", "year": y, "quarter": q, "period": f"Q{q} FY{y}",
              "page": 1, "derived": False, "source": "metrics"} for y, q, v in [(2026, 3, 2410), (2026, 4, 2575), (2027, 1, 2690), (2027, 2, 2860), (2026, 2, 2528)]]
    got = kn._pick(items, "Revenue")
    assert got["value"] == 2860 and got["period"] == "Q2 FY2027" and got["prior"] == 2528 and got["prior_period"] == "Q2 FY2026"
    no_prior = kn._pick([i for i in items if i["value"] != 2528], "Revenue")
    assert no_prior["value"] == 2860 and "prior" not in no_prior                 # never compares Q2 with Q1 or Q3
