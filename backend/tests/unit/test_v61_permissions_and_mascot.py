from app.services.auth_service import CurrentUser, has_permission, permissions_for_roles, _primary_role
from app.services.handoff_service import HandoffService


def test_reviewer_preserves_review_role_without_implicit_private_document_access():
    roles=("Reviewer",)
    user=CurrentUser(sub="reviewer-1", username="R", email=None, role=_primary_role(roles), roles=roles, permissions=permissions_for_roles(roles))
    assert user.role == "Reviewer"
    assert not has_permission(user, "docs:read_all")
    assert has_permission(user, "review:write")
    assert not has_permission(user, "admin:read")
    assert not has_permission(user, "docs:delete_all")


def test_multi_role_claim_selects_admin_independent_of_order():
    roles=("Analyst", "Admin")
    assert _primary_role(roles) == "Admin"
    assert "admin:read" in permissions_for_roles(roles)


def test_soft_low_score_does_not_handoff_when_confidence_is_healthy():
    trigger, reason = HandoffService().should_handoff(
        route="RAG", explicit=False, confidence=.70, no_evidence=False,
        numeric_verified=True, citation_verified=True, faithfulness=.20, relevance=.20,
    )
    assert trigger is False
    assert reason is None
