from types import SimpleNamespace

from app.services.llm_service import UsageTracker


def test_usage_tracker_accumulates_calls_and_models():
    tracker = UsageTracker()
    tracker.add(model="gpt-5.4-mini", operation="chat_completion", input_tokens=120, output_tokens=30, total_tokens=150)
    tracker.add(model="gpt-5.4-mini", operation="chat_completion", input_tokens=80, output_tokens=20, total_tokens=100)
    snap = tracker.snapshot()
    assert snap["input_tokens"] == 200
    assert snap["output_tokens"] == 50
    assert snap["total_tokens"] == 250
    assert snap["llm_calls"] == 2
    assert snap["models"]["gpt-5.4-mini"]["total_tokens"] == 250
