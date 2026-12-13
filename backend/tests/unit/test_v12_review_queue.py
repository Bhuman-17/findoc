"""v1.2 (28 Nov): shared review queue for Reviewer/Admin; status + note round-trip to the analyst; analysts see
only their own cases; the review flag reaches the database only inside the review endpoints. Offline."""

import re
from pathlib import Path

import pytest
from sqlalchemy import select

from app.db.models import HumanHandoff
from tests.unit.test_workspace_isolation import identity, workspace  # noqa: F401  (helper + fixture)


@pytest.fixture
def cases(workspace):  # noqa: F811
    with workspace.sessions() as db:
        db.add(HumanHandoff(reference_id='FD-TEST-1', trace_id='t1', user_sub='bob',
                            query='Proceed with investment despite escalation_flag = TRUE.',
                            reason='Risk/flag/issuer-limit rule requires human review; no approval was issued.',
                            context_json={'sql_rows': [{'asset_name': 'Emerging Market ETF', 'risk_score': 78, 'escalation_flag': True,
                                                        'owner_sub': 'bob'},
                                                       {'asset_name': 'Bond', 'risk_score': 20, 'escalation_flag': False}],
                                          'citations': [{'citation_id': 'D1', 'source_type': 'SQL', 'title': 'Your data'},
                                                        {'citation_id': 'S1', 'source_type': 'DOCUMENT',
                                                         'title': '07_Investment_Risk.pdf', 'page_number': 2}]}))
        db.commit()
    return workspace


@pytest.mark.parametrize('role', ['Reviewer', 'Admin'])
def test_reviewer_and_admin_list_cases_across_users_with_case_details(cases, role):
    from app.services.handoff_service import user_hash
    cases.current['user'] = identity(role, sub='carol')
    rows = {r['reference_id']: r for r in cases.client.get('/api/handoffs').json()}
    assert {'FD-TEST-1', 'alice-review', 'bob-review'} <= set(rows)
    case = rows['FD-TEST-1']
    assert case['user'] == user_hash('bob') and 'bob' not in str(case)
    assert case['query'].startswith('Proceed with investment') and case['reason'].startswith('Risk/flag')
    assert case['flagged_rows'] == [{'asset_name': 'Emerging Market ETF', 'risk_score': 78, 'escalation_flag': True}]
    assert case['policy_pages'] == ['07_Investment_Risk.pdf, p.2'] and case['status'] == 'open' and case['created_at']


def test_status_and_note_round_trip_to_the_analysts_box(cases):
    cases.current['user'] = identity('Reviewer', sub='carol')
    r = cases.client.patch('/api/handoffs/FD-TEST-1', json={'status': 'reviewing', 'note': 'Checking the EM ETF exposure.'})
    assert r.status_code == 200 and r.json()['note'] == 'Checking the EM ETF exposure.'
    listed = {x['reference_id']: x for x in cases.client.get('/api/handoffs').json()}['FD-TEST-1']
    assert listed['status'] == 'reviewing' and listed['note'] == 'Checking the EM ETF exposure.' and listed['updated_at']
    cases.current['user'] = identity('Analyst', sub='bob')
    mine = cases.client.get('/api/handoffs/FD-TEST-1/status').json()
    assert mine['status'] == 'reviewing' and mine['note'] == 'Checking the EM ETF exposure.'
    cases.current['user'] = identity('Admin', sub='dave')
    assert cases.client.patch('/api/handoffs/FD-TEST-1', json={'status': 'resolved'}).status_code == 200
    cases.current['user'] = identity('Analyst', sub='bob')
    mine = cases.client.get('/api/handoffs/FD-TEST-1/status').json()
    assert mine['status'] == 'resolved' and mine['note'] == 'Checking the EM ETF exposure.'   # status-only update keeps the note
    with cases.sessions() as db:
        row = db.scalar(select(HumanHandoff).where(HumanHandoff.reference_id == 'FD-TEST-1'))
        assert row.user_sub == 'bob' and row.context_json['sql_rows'][0]['risk_score'] == 78   # evidence kept


def test_analyst_sees_only_own_case_status(cases):
    cases.current['user'] = identity('Analyst', sub='alice')
    assert cases.client.get('/api/handoffs/FD-TEST-1/status').status_code == 404
    assert cases.client.get('/api/handoffs').status_code == 403
    assert cases.client.patch('/api/handoffs/FD-TEST-1', json={'status': 'resolved', 'note': 'x'}).status_code == 403


@pytest.mark.parametrize('payload', [{'status': 'approved'}, {'status': 'open', 'note': 5},
                                     {'status': 'open', 'note': 'x' * 2001}])
def test_invalid_updates_are_rejected(cases, payload):
    cases.current['user'] = identity('Reviewer', sub='carol')
    assert cases.client.patch('/api/handoffs/FD-TEST-1', json=payload).status_code == 400


def test_unknown_case_is_404(cases):
    cases.current['user'] = identity('Reviewer', sub='carol')
    assert cases.client.patch('/api/handoffs/FD-NOPE', json={'status': 'open'}).status_code == 404


def test_review_flag_is_sent_to_postgres_only_inside_review_scope():
    from app.core.settings import settings
    from app.db import scope
    sent = []

    class _Url:
        database = settings.db_name

    class _Engine:
        url = _Url()

    class _Dialect:
        name = 'postgresql'

    class _Conn:
        dialect = _Dialect()
        engine = _Engine()

        def exec_driver_sql(self, sql, params):
            sent.append((sql, params))

    scope.transaction_scope(_Conn())
    with scope.database_scope('bob'), scope.review_scope():
        scope.transaction_scope(_Conn())
    scope.transaction_scope(_Conn())
    assert "set_config('findoc.review'" in sent[0][0]
    assert [p[2] for _, p in sent] == ['off', 'on', 'off'] and sent[1][1][0] == 'bob'


def test_neon_sql_grants_reviewers_select_and_update_only_and_keeps_the_guarded_fence():
    from app.core.settings import PROJECT_ROOT
    sql = (Path(PROJECT_ROOT) / 'docs/sql/v12_review_queue.sql').read_text(encoding='utf-8')
    body = '\n'.join(line for line in sql.split('COMMIT;')[0].splitlines() if not line.lstrip().startswith('--'))
    assert body.count('CREATE POLICY') == 5
    assert 'findoc_review_read ON "public"."findoc_handoffs" FOR SELECT' in body
    assert 'findoc_review_update ON "public"."findoc_handoffs" FOR UPDATE' in body
    assert 'AS RESTRICTIVE FOR INSERT' in body and 'AS RESTRICTIVE FOR DELETE' in body
    fence = body.split('CREATE POLICY findoc_fence')[1].split(';')[0]
    assert 'pg_has_role' in fence     # production guard: the maintenance escape still requires owner privileges
    for stmt in body.split(';'):
        if 'CREATE POLICY findoc_review_no_' in stmt:
            assert 'findoc.review' not in stmt
    assert set(re.findall(r'ON "public"\."(\w+)"', body)) == {'findoc_handoffs'}
