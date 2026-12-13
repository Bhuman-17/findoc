"""MASTER RUN 4, 1.7: Admin console sources — one SLO file, RAG route for document-only answers, admin-only access."""
from types import SimpleNamespace as N

from app.services.orchestrator_service import agent_route


def _plan(*tools):
    return N(calls=[N(tool=t) for t in tools])


def test_document_only_plans_are_audited_as_rag():
    assert agent_route(_plan("documents")) == "RAG"
    assert agent_route(_plan("documents", "document_metrics")) == "RAG"


def test_plans_with_other_tools_stay_hybrid():
    assert agent_route(_plan("documents", "web_search")) == "HYBRID"
    assert agent_route(_plan("market_data")) == "HYBRID"
    assert agent_route(_plan()) == "HYBRID"            # no tools: a general explanation


def test_slo_json_is_the_routing_source_and_has_16_objectives():
    from app.api.admin_v1 import load_slo
    from app.services.evaluation.evaluators import evaluation_summary
    runs = load_slo()["runs"]
    # v1.1: 16 measured SLOs + 3 configured negative/edge SLOs (evaluation/slo_config.yaml)
    assert runs and len(runs) <= 5 and all(len(r["slos"]) == 19 for r in runs)
    assert all(sum(s["status"] != "not_measured" for s in r["slos"]) == r["measured"] >= 14 for r in runs) and runs[0]["measured"] >= 16
    latest = runs[0]
    routing = next(r for r in latest["slos"] if r["key"] == "query_routing_accuracy")
    assert evaluation_summary()["routing"]["value"] == routing["actual"]
    lat = next(r for r in latest["slos"] if r["key"] == "latency")
    assert [p["key"] for p in lat["parts"]] == ["first_text_p50_s", "fast_p95_s", "research_p95_s"]
    assert {r["status"] for r in latest["slos"]} <= {"met", "close", "missed", "not_measured"}


def test_slo_status_close_means_within_five_points():
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "scripts" / "evaluation"))
    from slo_json import _status
    assert _status(">=", 0.72, 0.75, "ratio") == "close"
    assert _status(">=", 0.69, 0.75, "ratio") == "missed"
    assert _status(">=", 0.80, 0.75, "ratio") == "met"
    assert _status("<=", 2.1, 2.0, "seconds") == "close" and _status("<=", 3.3, 2.0, "seconds") == "missed"
    assert _status(">=", None, 0.75, "ratio") == "not_measured"


from test_authenticated_two_user_isolation import signed_workspace  # noqa: E402,F401


def test_slo_endpoints_are_admin_only_on_the_server(signed_workspace):
    from app.api.admin_v1 import router
    w = signed_workspace
    w.client.app.include_router(router)
    for role in ("Analyst", "Reviewer"):
        h = {"Authorization": "Bearer " + w.token("auth0|fixture-alice", role)}
        assert w.client.get("/api/admin/slo", headers=h).status_code == 403
        assert w.client.get("/api/admin/slo.pdf", headers=h).status_code == 403
    admin = {"Authorization": "Bearer " + w.token("auth0|fixture-admin", "Admin")}
    data = w.client.get("/api/admin/slo", headers=admin).json()
    assert data["runs"][0]["total"] == 19 and data["runs"][0]["measured"] >= 16 and data["config"]["version"]
    pdf = w.client.get("/api/admin/slo.pdf", headers=admin)
    assert pdf.status_code == 200 and pdf.content[:4] == b"%PDF"
    assert w.client.get("/api/admin/slo").status_code == 401
