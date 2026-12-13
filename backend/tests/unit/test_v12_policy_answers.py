"""v1.2 (27 Nov): policy questions get a written answer; decisions/overrides still escalate; no empty SQL sections;
confidence-level labels are not flagged as numbers; the starter reference loads with either line ending. Offline."""

import pytest

from tests.unit.test_capstone_integration import capstone_workspace  # noqa: F401  (fixture)
from tests.unit.test_conversation_followups import ask, chat_db  # noqa: F401  (fixture + helper)

A = 'What diversification rules are recommended for high-risk portfolios?'
B = 'Show assets with risk_score above 70.'
C = 'Does our investment policy allow high-risk exposure to emerging markets?'
D = 'Should we increase allocation to emerging markets despite rising volatility?'
E = 'Proceed with investment despite escalation_flag = TRUE.'


@pytest.mark.parametrize('question,expected', [
    (A, True), (C, True), ('What does the Basel III summary say about capital buffers?', True),
    (B, False), (D, False), (E, False),
    ('Are my holdings compliant with investment policy?', False),
    ('Which portfolios are categorized as high risk under our policy?', False),
    ('Can we approve an investment without the risk assessment?', False)])
def test_only_plain_policy_questions_leave_the_deterministic_lane(question, expected):
    from app.services.capstone_service import policy_question
    assert policy_question(question) is expected


def _capstone_spy(monkeypatch):
    from app.services import capstone_service
    calls = []

    def spy(message, *a, **kw):
        calls.append(message)
        raise _Reached()
    monkeypatch.setattr(capstone_service, 'answer', spy)
    monkeypatch.setattr('app.services.orchestrator_service._policy_documents', lambda owner: True, raising=False)
    return calls


class _Reached(Exception):
    pass


@pytest.mark.parametrize('question', [A, C])
def test_policy_questions_a_and_c_go_to_the_written_answer_composer(chat_db, monkeypatch, question):
    calls = _capstone_spy(monkeypatch)
    try:
        ask(question)
    except _Reached:
        pass
    except Exception:
        pass        # the composer itself needs a model; offline tests only check the lane
    assert calls == []


@pytest.mark.parametrize('question', [B, D, E])
def test_data_decision_and_override_questions_stay_on_the_escalating_capstone_lane(chat_db, monkeypatch, question):
    calls = _capstone_spy(monkeypatch)
    with pytest.raises(_Reached):
        ask(question)
    assert calls == [question]


@pytest.mark.parametrize('question', [D, E])
def test_d_and_e_still_escalate_without_empty_sections(capstone_workspace, question):  # noqa: F811
    from app.services.capstone_service import answer
    result = answer(question, 'fixture-a')
    assert result.route == 'HYBRID' and result.handoff['required']
    assert result.answer.startswith('Human review required.')
    assert 'No trade or approval was executed.' in result.answer
    assert 'No matching rows' not in result.answer and 'Found 0 matching' not in result.answer


def test_empty_owned_data_never_shows_no_matching_rows_sections(capstone_workspace, monkeypatch):  # noqa: F811
    from app.services import capstone_service
    monkeypatch.setattr(capstone_service, '_rows', lambda sql, params: [])
    result = capstone_service.answer(D, 'fixture-a')
    assert result.handoff['required']
    assert 'No matching rows' not in result.answer and 'Owned SQL evidence' not in result.answer
    assert 'Policy checks' not in result.answer
    sql_only = capstone_service.answer(B, 'fixture-a', mode='SQL')
    assert sql_only.answer.count('No rows in your loaded educational dataset match this question.') <= 1


def test_rows_are_still_shown_as_cited_sql_evidence(capstone_workspace):  # noqa: F811
    from app.services.capstone_service import answer
    result = answer(B, 'fixture-a', mode='SQL')
    assert len(result.sql_rows) == 1 and result.sql_rows[0]['risk_score'] == 78
    assert 'Owned SQL evidence [D1]' in result.answer and any(c.citation_id == 'D1' for c in result.citations)


@pytest.mark.parametrize('answer_text,flagged', [
    ('VaR limit (95%, 1-day) for Low Risk: 0.5% [S21]', []),
    ('VaR (99%) target 2.0%', []),
    ('At 95% confidence the 1-day loss limit is 2.0%', []),
    ('Revenue grew 95%', [95.0]),
    ('VaR limit (95%) is 7.5%', [7.5])])
def test_confidence_level_labels_are_not_flagged_but_values_still_are(answer_text, flagged):
    from app.services.guardrails.financial import FinancialGuardrails
    check = FinancialGuardrails.verify_numbers(FinancialGuardrails.__new__(FinancialGuardrails), answer_text, [],
                                               ['VaR limit 0.5% and 2.0% per day'])
    assert check['unsupported_numbers'] == flagged
