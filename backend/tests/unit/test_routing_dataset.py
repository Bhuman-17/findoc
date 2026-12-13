from app.services.evaluation.evaluators import evaluate_routing


def test_routing_slo():
    result = evaluate_routing()
    assert result["value"] >= 0.90
