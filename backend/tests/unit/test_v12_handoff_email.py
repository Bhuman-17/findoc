"""v1.2 (28 Nov): a decision-review case (FD-...) sends one background email to SUPPORT_EMAIL with the existing
SMTP settings. Off by default; never delays or fails the answer; no user email in the body. Offline (mocked SMTP)."""

import threading

import pytest

from tests.unit.test_capstone_integration import capstone_workspace  # noqa: F401  (fixture)

E = 'Proceed with investment despite escalation_flag = TRUE.'
B = 'Show assets with risk_score above 70.'
A = 'What diversification rules are recommended for high-risk portfolios?'


class _FakeSMTP:
    sent: list = []
    fail = False

    def __init__(self, host, port, timeout=None):
        if _FakeSMTP.fail:
            raise OSError('smtp down')

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def starttls(self):
        pass

    def login(self, user, password):
        pass

    def sendmail(self, sender, recipients, message):
        _FakeSMTP.sent.append((sender, recipients, message))


@pytest.fixture
def smtp(monkeypatch):
    from app.core.settings import settings
    from app.services import handoff_service
    _FakeSMTP.sent = []
    _FakeSMTP.fail = False
    monkeypatch.setattr(handoff_service.smtplib, 'SMTP', _FakeSMTP)
    monkeypatch.setattr(handoff_service, '_SENT', set())
    for key, value in {'handoff_email_enabled': True, 'smtp_host': 'smtp.test', 'smtp_username': 'bot',
                       'smtp_password': 'pw', 'application_email': 'bot@findoc.test',
                       'support_email': 'review@findoc.test', 'frontend_url': 'https://app.test'}.items():
        monkeypatch.setattr(settings, key, value)
    return _FakeSMTP


def _drain():
    for t in threading.enumerate():
        if t.name == 'findoc-review-email':
            t.join(5)


def _decoded(raw):
    import email
    msg = email.message_from_string(raw)
    from email.header import decode_header, make_header
    return str(make_header(decode_header(msg['Subject']))), msg.get_payload(decode=True).decode('utf-8')


def test_flag_defaults_to_false():
    from app.core.settings import Settings
    assert Settings.model_fields['handoff_email_enabled'].default is False


def test_decision_review_case_sends_one_email_with_case_details(capstone_workspace, smtp):  # noqa: F811
    from app.services.capstone_service import answer
    result = answer(E, 'fixture-a')
    _drain()
    case = result.handoff['reference_id']
    assert case.startswith('FD-') and result.audit['decision_review_requested'] is True
    assert len(smtp.sent) == 1
    sender, recipients, raw = smtp.sent[0]
    assert recipients == ['review@findoc.test']
    subject, body = _decoded(raw)
    assert subject == f'FinDoc: human review needed — {case}'
    assert E in body and f'Case: {case}' in body and 'Reason: ' in body and 'Time (UTC): ' in body
    assert 'Flagged rows:' in body and 'escalation_flag=True' in body
    assert 'Policy pages cited:' in body and ', p.' in body
    assert f'https://app.test/#conversation={result.conversation_id}' in body
    assert 'fixture-a' not in body


def test_one_email_per_case_even_if_notified_again(smtp):
    from app.services.handoff_service import handoff_service
    assert handoff_service.notify(reference='FD-1', query='q', user_sub='u', reason='r') is True
    assert handoff_service.notify(reference='FD-1', query='q', user_sub='u', reason='r') is False
    _drain()
    assert len(smtp.sent) == 1


def test_no_email_for_answers_without_a_decision_review(capstone_workspace, smtp):  # noqa: F811
    from app.services.capstone_service import answer
    answer(B, 'fixture-a', mode='SQL')        # escalated row shown, but no decision was requested
    answer('Which portfolios are categorized as high risk under our policy?', 'fixture-a')
    _drain()
    assert smtp.sent == []


def test_no_email_when_the_flag_is_off(capstone_workspace, smtp, monkeypatch):  # noqa: F811
    from app.core.settings import settings
    from app.services.capstone_service import answer
    monkeypatch.setattr(settings, 'handoff_email_enabled', False)
    result = answer(E, 'fixture-a')
    _drain()
    assert result.handoff['required'] and smtp.sent == []


def test_answer_is_still_returned_when_smtp_raises(capstone_workspace, smtp, caplog):  # noqa: F811
    from app.services.capstone_service import answer
    smtp.fail = True
    with caplog.at_level('WARNING', logger='app.services.handoff_service'):
        result = answer(E, 'fixture-a')
        _drain()
    assert result.answer.startswith('Human review required.') and result.handoff['status'] == 'open'
    assert smtp.sent == []
    assert any('not sent (OSError)' in r.getMessage() for r in caplog.records)
    assert not any('review@findoc.test' in r.getMessage() or 'pw' in r.getMessage().split() for r in caplog.records)


def test_body_has_hashed_user_id_and_never_the_users_email():
    from app.services.handoff_service import review_email, user_hash
    subject, body = review_email(reference='FD-2', query='Escalate this for me, reach me at someone@example.com',
                                 user_sub='auth0|abc123', reason='Decision requested',
                                 rows=[{'asset_name': 'EM ETF', 'risk_score': 78, 'escalation_flag': True,
                                        'owner_sub': 'auth0|abc123', 'email': 'someone@example.com'}])
    assert 'someone@example.com' not in body and 'auth0|abc123' not in body
    assert f'User (hashed id): {user_hash("auth0|abc123")}' in body
    assert 'asset_name=EM ETF' in body and 'risk_score=78' in body


def test_main_path_handoff_create_queues_in_background(smtp, monkeypatch):
    from app.services import handoff_service as module

    class _Db:
        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def add(self, row):
            pass

        def commit(self):
            pass
    monkeypatch.setattr(module, 'SessionLocal', _Db)
    result = module.handoff_service.create(trace_id='t', user_sub='auth0|x', query='Escalate to a human analyst',
                                           reason='Explicit expert-review request', context={'conversation_id': 'c1'})
    _drain()
    assert result['email_queued'] is True and len(smtp.sent) == 1
