from app.services.handoff_service import HandoffService


def test_explicit_handoff():
    trigger, reason = HandoffService().should_handoff(route="HANDOFF", explicit=True, confidence=.99, no_evidence=False, numeric_verified=True)
    assert trigger is True
    assert "Explicit" in reason


def test_isolated_validator_warning_does_not_create_false_handoff():
    trigger, reason = HandoffService().should_handoff(route="SQL", explicit=False, confidence=.9, no_evidence=False, numeric_verified=False)
    assert (trigger, reason) == (False, None)


def test_soft_judge_scores_and_low_confidence_alone_do_not_escalate():
    trigger, reason = HandoffService().should_handoff(
        route="RAG", explicit=False, confidence=.05, no_evidence=False,
        numeric_verified=True, citation_verified=True,
        faithfulness=.03, relevance=.04,
    )
    assert (trigger, reason) == (False, None)


def test_missing_evidence_alone_is_not_a_human_review_case():
    trigger, reason = HandoffService().should_handoff(
        route="RAG", explicit=False, confidence=.05, no_evidence=True,
        numeric_verified=False, citation_verified=False,
    )
    assert (trigger, reason) == (False, None)


def test_unresolved_conflicting_financial_evidence_requires_review():
    trigger, reason = HandoffService().should_handoff(
        route="HYBRID", explicit=False, confidence=.9, no_evidence=False,
        numeric_verified=True, citation_verified=True, conflicting_evidence=True,
    )
    assert trigger is True
    assert "Conflicting financial evidence" in reason
