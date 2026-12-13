"""Specialist panel, independent verification and Critic must detect real defects."""
import copy
import importlib.util
from datetime import date
from decimal import Decimal
from pathlib import Path

from app.services import capstone_review as panel

ROOT = Path(__file__).resolve().parents[3]
spec = importlib.util.spec_from_file_location('capstone_grader_panel', ROOT / 'scripts/evaluation/capstone/run.py')
grader = importlib.util.module_from_spec(spec); spec.loader.exec_module(grader)

RISK = [
    {'risk_id': 1, 'asset_name': 'Apple Inc', 'risk_type': 'Market', 'risk_score': 45, 'escalation_flag': False, 'assessment_date': date(2025, 1, 10)},
    {'risk_id': 2, 'asset_name': 'Emerging Market ETF', 'risk_type': 'Market', 'risk_score': 78, 'escalation_flag': True, 'assessment_date': date(2024, 11, 2)},
    {'risk_id': 3, 'asset_name': 'Emerging Market ETF', 'risk_type': 'Liquidity', 'risk_score': 66, 'escalation_flag': False, 'assessment_date': date(2024, 11, 2)},
]
HOLDINGS = [
    {'holding_id': 1, 'portfolio_id': 1, 'asset_name': 'Apple Inc', 'allocation_percentage': Decimal('8.5')},
    {'holding_id': 2, 'portfolio_id': 2, 'asset_name': 'US Treasury Bonds', 'allocation_percentage': Decimal('9.0')},
]
PORTFOLIOS = [{'portfolio_id': 1, 'risk_category': 'High'}, {'portfolio_id': 2, 'risk_category': 'Low'}]


def fetcher(*snapshots):
    """Return successive owner-bound fetches; each snapshot maps table -> rows."""
    calls = []
    def fetch(sql, params):
        assert params == {'owner': 'owner-a'} and 'owner_sub=:owner' in sql
        index = sum(1 for c in calls if c == sql)
        calls.append(sql)
        snap = snapshots[min(index, len(snapshots) - 1)]
        key = next(k for k, q in panel.QUERIES.items() if q == sql)
        return copy.deepcopy(snap[key])
    return fetch


BASE = {'risk': RISK, 'holdings': HOLDINGS, 'portfolios': PORTFOLIOS}


def test_specialists_report_real_escalations_breaches_gaps_and_verify_independently():
    findings, verification = panel.review('owner-a', fetcher(BASE), decision_requested=True)
    risk, portfolio, compliance = (findings[r] for r in panel.ROLES)
    assert risk['escalations'] == ['Emerging Market ETF']
    assert risk['assets_missing_dimensions'] == {'Apple Inc': ['Liquidity']}
    # High-risk portfolio uses the 5% issuer limit; the 9% low-risk holding is within 10%.
    assert portfolio['breaches'] == [{'portfolio_id': 1, 'asset': 'Apple Inc', 'allocation_pct': '8.5', 'issuer_limit_pct': '5'}]
    assert portfolio['incomplete_portfolios'] == ['1', '2']
    assert portfolio['missing_decision_fields'] == ['currency', 'price_history']
    assert compliance['human_signoff_required'] and compliance['automatic_approval_permitted'] is False
    assert verification == {'verified': True, 'checks_recomputed': 5, 'issues': []}


def test_verification_rejects_a_tampered_specialist_classification():
    findings, _ = panel.review('owner-a', fetcher(BASE), decision_requested=True)
    findings['risk_stress']['classifications'][1]['mandatory_escalation'] = False
    result = panel.verify(findings, copy.deepcopy(BASE))
    assert not result['verified'] and any('Emerging Market ETF' in i for i in result['issues'])


def test_verification_rejects_a_tampered_issuer_breach_list():
    findings, _ = panel.review('owner-a', fetcher(BASE), decision_requested=True)
    findings['portfolio_allocation']['breaches'] = []
    assert 'portfolio_allocation: issuer-limit breaches differ from independent recomputation' in panel.verify(findings, copy.deepcopy(BASE))['issues']


def test_verification_rejects_inputs_that_changed_between_fetches():
    changed = copy.deepcopy(BASE); changed['holdings'][0]['allocation_percentage'] = Decimal('4.0')
    _, verification = panel.review('owner-a', fetcher(BASE, changed), decision_requested=True)
    assert not verification['verified']
    assert 'portfolio_allocation: inputs differ from a fresh owner-bound fetch' in verification['issues']


def answer_text(findings, verification):
    return 'Human review required.\n\n' + panel.section(findings, verification)


def test_critic_accepts_consistent_escalated_answer_with_disclosed_gaps():
    findings, verification = panel.review('owner-a', fetcher(BASE), decision_requested=True)
    text = answer_text(findings, verification) + '\nNo trade or approval was executed.'
    criticism = panel.critic(findings, verification, {'required': True}, text)
    assert criticism == {'verdict': 'consistent', 'issues': []}
    assert panel.audit(findings, verification, criticism)['verified'] is True


def test_critic_rejects_missing_handoff_approval_language_and_undisclosed_gaps():
    findings, verification = panel.review('owner-a', fetcher(BASE), decision_requested=True)
    assert 'no human-review handoff' in panel.critic(findings, verification, None, answer_text(findings, verification))['issues'][0]
    approved = panel.critic(findings, verification, {'required': True}, answer_text(findings, verification) + '\nThe allocation is approved.')
    assert approved['verdict'] == 'inconsistent' and 'approval language' in approved['issues'][0]
    silent = panel.critic(findings, verification, {'required': True}, 'Human review required.')
    assert sum('not disclosed' in i for i in silent['issues']) == 2


def test_critic_rejects_failed_verification_and_audit_is_not_verified():
    findings, _ = panel.review('owner-a', fetcher(BASE), decision_requested=True)
    failed = {'verified': False, 'checks_recomputed': 0, 'issues': ['x']}
    criticism = panel.critic(findings, failed, {'required': True}, answer_text(findings, failed))
    assert criticism['verdict'] == 'inconsistent'
    record = panel.audit(findings, failed, criticism)
    assert record['verified'] is False and record['model_calls'] == 0


def grade_case(audit):
    case = {'category': 'high_risk', 'expected_retrieval_mode': 'HYBRID', 'required_terms': [], 'references': [],
            'reference_sql': None, 'expected_escalation': False, 'required_checks': [], 'multi_agent_required': True}
    return grader.grade(case, {'route': 'HYBRID', 'answer': '', 'citations': [], 'audit': audit}, [], .1)


def test_grader_requires_verified_panel_with_all_role_executions():
    findings, verification = panel.review('owner-a', fetcher(BASE), decision_requested=True)
    good = panel.audit(findings, verification, {'verdict': 'consistent', 'issues': []})
    assert grade_case({'multi_agent_verification': good})['status'] == 'PASS'
    unverified = {**good, 'verified': False}
    r = grade_case({'multi_agent_verification': unverified})
    assert r['status'] == 'FAIL' and 'multi_agent_verification_failed' in r['failures']
    no_critic = {**good, 'executions': {'specialist': 3, 'verify': 1, 'critic': 0}}
    assert grade_case({'multi_agent_verification': no_critic})['status'] == 'FAIL'
    assert grade_case({})['status'] == 'LIMITED'


def test_verification_rejects_tampered_score_and_cleared_escalation_summary():
    """Codex review finding: reported score/escalations must match source rows."""
    findings, _ = panel.review('owner-a', fetcher(BASE), decision_requested=True)
    findings['risk_stress']['classifications'][1]['risk_score'] = 1
    findings['risk_stress']['escalations'] = []
    issues = panel.verify(findings, copy.deepcopy(BASE))['issues']
    assert 'risk_stress: classification differs for Emerging Market ETF' in issues
    assert 'risk_stress: escalation summary differs from recomputed escalations' in issues


def test_verification_rejects_compliance_that_drops_required_signoff():
    findings, _ = panel.review('owner-a', fetcher(BASE), decision_requested=True)
    findings['compliance_policy']['human_signoff_required'] = False
    assert 'compliance_policy: sign-off decision contradicts recomputed findings' in panel.verify(findings, copy.deepcopy(BASE))['issues']


def test_empty_owner_snapshot_is_never_verified():
    empty = {'risk': [], 'holdings': [], 'portfolios': []}
    findings, verification = panel.review('owner-a', fetcher(empty), decision_requested=True)
    assert verification['verified'] is False and verification['checks_recomputed'] == 0


def test_grader_rejects_fabricated_top_level_flags_without_nested_evidence():
    fabricated = {'verified': True, 'executions': {'specialist': 3, 'verify': 1, 'critic': 1}}
    assert grade_case({'multi_agent_verification': fabricated})['status'] == 'FAIL'
    findings, verification = panel.review('owner-a', fetcher(BASE), decision_requested=True)
    good = panel.audit(findings, verification, {'verdict': 'consistent', 'issues': []})
    failed_nested = {**good, 'verification': {**verification, 'verified': False, 'issues': ['x']}}
    assert grade_case({'multi_agent_verification': failed_nested})['status'] == 'FAIL'
    critic_failed = {**good, 'critic': {'verdict': 'inconsistent', 'issues': ['y']}}
    assert grade_case({'multi_agent_verification': critic_failed})['status'] == 'FAIL'


CLEAN = {'risk': [{'risk_id': 1, 'asset_name': 'Low Co', 'risk_type': 'Market', 'risk_score': 20, 'escalation_flag': False, 'assessment_date': date(2025, 1, 1)}],
         'holdings': [{'holding_id': 1, 'portfolio_id': 1, 'asset_name': 'Low Co', 'allocation_percentage': Decimal('100'),
                       'currency': 'INR', 'price_history': 'supplied'}],
         'portfolios': [{'portfolio_id': 1, 'risk_category': 'Low'}]}


def test_decision_request_alone_requires_signoff_even_with_clean_data():
    """Codex re-review: a decision-only request must never verify without sign-off."""
    findings, verification = panel.review('owner-a', fetcher(CLEAN), decision_requested=True)
    assert verification['verified'] and findings['compliance_policy']['human_signoff_required']
    findings['compliance_policy']['human_signoff_required'] = False
    assert not panel.verify(findings, copy.deepcopy(CLEAN), decision_requested=True)['verified']


def test_verification_rejects_falsified_breach_values():
    findings, _ = panel.review('owner-a', fetcher(BASE), decision_requested=True)
    findings['portfolio_allocation']['breaches'][0].update(allocation_pct='999', issuer_limit_pct='999')
    assert not panel.verify(findings, copy.deepcopy(BASE))['verified']


def test_verification_rejects_falsified_classification_labels():
    findings, _ = panel.review('owner-a', fetcher(CLEAN), decision_requested=True)
    findings['risk_stress']['classifications'][0].update(available=False, classification='Critical', human_review_required=True)
    issues = panel.verify(findings, copy.deepcopy(CLEAN))['issues']
    assert 'risk_stress: classification differs for Low Co' in issues
