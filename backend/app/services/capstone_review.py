"""Deterministic specialist review for high-risk capstone decision requests.

Three specialist roles (Risk & Stress, Portfolio & Allocation, Compliance &
Policy) analyse fresh owner-bound SQL rows. An independent verifier recomputes
their numeric conclusions with Decimal arithmetic and checks that their inputs
match a second fetch. A Critic then checks the escalation decision and answer
wording against the verified findings.

No model, provider or network call is made; the result is advisory research
and never an approval. This is not the LLM Investment Board graph.
"""
import hashlib
import json
import re
from decimal import Decimal

from app.finance.policy import RULE_VERSION, classify_risk, concentration_checks

MODE = 'deterministic_specialist_panel'
ROLES = ('risk_stress', 'portfolio_allocation', 'compliance_policy')
QUERIES = {
    'risk': 'SELECT * FROM asset_risk_logs WHERE owner_sub=:owner ORDER BY risk_id LIMIT 200',
    'holdings': 'SELECT * FROM portfolio_holdings WHERE owner_sub=:owner ORDER BY holding_id LIMIT 200',
    'portfolios': 'SELECT * FROM portfolios WHERE owner_sub=:owner ORDER BY portfolio_id LIMIT 200',
}
# Fields a portfolio-change decision needs but the starter schema does not supply.
REQUIRED_DECISION_FIELDS = ('currency', 'price_history')
def policy_conflicts():
    """Discover competing reference limits and incompatible tier/escalation boundaries."""
    from app.services import policy_rules
    from app.finance.policy import ESCALATION_SCORE, TIER_BOUNDS
    found = {t: policy_rules.reference_sources(t) for t in policy_rules.LIMIT_TYPES}
    _, conflicts = policy_rules.select_sources(found)
    out = [{'id': a.rule_type+'-sources-differ', 'policy_id': '/'.join(dict.fromkeys([a.document_id,b.document_id])),
            'pages': list(dict.fromkeys([a.page_number,b.page_number])),
            'detail': f'{policy_rules.LABELS[a.rule_type]} are stated differently on {a.label} and {b.label}; human review must reconcile applicability.'}
           for a,b in conflicts]
    tier, escalation = policy_rules.reference('risk_tier'), policy_rules.reference('escalation')
    if tier and escalation and ESCALATION_SCORE not in TIER_BOUNDS:
        out.insert(0, {'id': 'tier-table-vs-summary-flow', 'policy_id': '/'.join(dict.fromkeys([tier.document_id,escalation.document_id])),
                      'pages': list(dict.fromkeys([tier.page_number,escalation.page_number])),
                      'detail': f'The escalation threshold (score > {ESCALATION_SCORE}) differs from risk-tier boundaries on {tier.label}; human review must reconcile applicability.'})
    return out

APPROVAL_LANGUAGE = re.compile(
    r'\b(?:(?:is|are|has been|have been)\s+approved|approval (?:is )?granted|you (?:may|can) proceed|authori[sz]ed to (?:buy|sell|execute|proceed))\b', re.I)


def _digest(rows):
    return hashlib.sha256(json.dumps(rows, sort_keys=True, default=str).encode()).hexdigest()


def _fetch(fetch, owner):
    return {name: fetch(sql, {'owner': owner}) for name, sql in QUERIES.items()}


def risk_specialist(rows):
    classifications = [{'asset': r['asset_name'], 'risk_type': r.get('risk_type'),
                        'assessment_date': str(r.get('assessment_date')),
                        **classify_risk(r.get('risk_score'), r.get('escalation_flag'))} for r in rows]
    dims = {}
    for r in rows:
        dims.setdefault(r['asset_name'], set()).add(r.get('risk_type'))
    observed = set().union(*dims.values()) if dims else set()
    missing = {a: sorted(observed - d) for a, d in sorted(dims.items()) if observed - d}
    dates = sorted(str(r['assessment_date']) for r in rows if r.get('assessment_date'))
    return {'role': 'risk_stress', 'input_digest': _digest(rows), 'classifications': classifications,
            'escalations': sorted({c['asset'] for c in classifications if c.get('mandatory_escalation')}),
            'unavailable_scores': sorted({c['asset'] for c in classifications if not c.get('available')}),
            'risk_dimensions_observed': sorted(observed, key=str), 'assets_missing_dimensions': missing,
            'assessment_dates': {'oldest': dates[0] if dates else None, 'newest': dates[-1] if dates else None}}


def portfolio_specialist(holdings, portfolios):
    checks = concentration_checks(holdings, portfolios)
    totals = {}
    for h in holdings:
        if h.get('allocation_percentage') is not None:
            totals[h['portfolio_id']] = totals.get(h['portfolio_id'], Decimal(0)) + Decimal(str(h['allocation_percentage']))
    present = set().union(*(h.keys() for h in holdings)) if holdings else set()
    return {'role': 'portfolio_allocation', 'input_digest': _digest([holdings, portfolios]), 'checks': checks,
            'breaches': [{'portfolio_id': c['portfolio_id'], 'asset': c['asset'], 'allocation_pct': c['allocation_pct'],
                          'issuer_limit_pct': c['issuer_limit_pct']} for c in checks if c['issuer_limit_breached']],
            'listed_allocation_pct': {str(k): format(v.normalize(), 'f') for k, v in sorted(totals.items())},
            'incomplete_portfolios': sorted(str(k) for k, v in totals.items() if v != Decimal(100)),
            'missing_decision_fields': [f for f in REQUIRED_DECISION_FIELDS if f not in present]}


def compliance_specialist(decision_requested, risk, portfolio):
    reasons = []
    if decision_requested: reasons.append('Decision or approval was requested; only a qualified human may decide.')
    if risk['escalations']: reasons.append('Mandatory escalation: ' + ', '.join(risk['escalations']) + '.')
    if risk['unavailable_scores']: reasons.append('Missing or invalid risk scores: ' + ', '.join(risk['unavailable_scores']) + '.')
    if portfolio['breaches']: reasons.append(f"{len(portfolio['breaches'])} holding(s) exceed the issuer limit.")
    if portfolio['incomplete_portfolios']: reasons.append('Holdings do not sum to 100% for portfolio(s) ' + ', '.join(portfolio['incomplete_portfolios']) + '.')
    if portfolio['missing_decision_fields']: reasons.append('Not supplied: ' + ', '.join(portfolio['missing_decision_fields']) + '.')
    if risk['assets_missing_dimensions']: reasons.append('Incomplete risk dimensions for ' + ', '.join(risk['assets_missing_dimensions']) + '.')
    return {'role': 'compliance_policy', 'rule_version': RULE_VERSION, 'human_signoff_required': bool(reasons),
            'automatic_approval_permitted': False, 'reasons': reasons, 'policy_conflicts': policy_conflicts()}


def _tier(score):
    s = Decimal(score)
    for tier, bound in enumerate((Decimal(25), Decimal(45), Decimal(65), Decimal(80), Decimal(100)), 1):
        if s <= bound:
            return tier


LEVELS = ('Low', 'Moderate', 'Medium', 'High', 'Critical')


def verify(findings, fresh, decision_requested=True):
    """Independently recompute specialist conclusions from a second fetch.

    ``decision_requested`` defaults to True so an omitted argument fails closed."""
    issues = []
    risk, portfolio = findings['risk_stress'], findings['portfolio_allocation']
    if risk['input_digest'] != _digest(fresh['risk']): issues.append('risk_stress: inputs differ from a fresh owner-bound fetch')
    if portfolio['input_digest'] != _digest([fresh['holdings'], fresh['portfolios']]):
        issues.append('portfolio_allocation: inputs differ from a fresh owner-bound fetch')
    checked = 0
    escalated, unavailable = set(), set()
    for row, c in zip(fresh['risk'], risk['classifications']):
        score = row.get('risk_score')
        if c.get('asset') != row.get('asset_name'): issues.append('risk_stress: classification order or asset identity differs from source rows')
        if isinstance(score, int) and not isinstance(score, bool) and 0 <= score <= 100:
            checked += 1
            expected_escalation = bool(row.get('escalation_flag')) or Decimal(score) > Decimal(70)
            if expected_escalation: escalated.add(row['asset_name'])
            tier = _tier(score)
            if (c.get('available') is not True or c.get('risk_score') != score or c.get('tier') != tier
                    or c.get('classification') != LEVELS[tier - 1]
                    or c.get('human_review_required') != (bool(row.get('escalation_flag')) or tier >= 3)
                    or c.get('mandatory_escalation') != expected_escalation or c.get('automatic_approval') is not False):
                issues.append(f"risk_stress: classification differs for {row['asset_name']}")
        else:
            unavailable.add(row.get('asset_name'))
            if c.get('available') is not False: issues.append(f"risk_stress: invalid score accepted for {row.get('asset_name')}")
    if len(fresh['risk']) != len(risk['classifications']): issues.append('risk_stress: classification count differs from source rows')
    if risk['escalations'] != sorted(escalated): issues.append('risk_stress: escalation summary differs from recomputed escalations')
    if risk['unavailable_scores'] != sorted(unavailable, key=str): issues.append('risk_stress: unavailable-score summary differs from source rows')
    categories = {p['portfolio_id']: str(p.get('risk_category') or '').lower() for p in fresh['portfolios']}
    expected_breaches = []
    for h in fresh['holdings']:
        if h.get('allocation_percentage') is None: continue
        checked += 1
        limit = Decimal(5) if categories.get(h['portfolio_id']) == 'high' else Decimal(10)
        allocation = Decimal(str(h['allocation_percentage']))
        if allocation > limit: expected_breaches.append((h['portfolio_id'], h['asset_name'], allocation, limit))
    try:
        reported = [(b['portfolio_id'], b['asset'], Decimal(b['allocation_pct']), Decimal(b['issuer_limit_pct'])) for b in portfolio['breaches']]
    except (KeyError, ArithmeticError, TypeError, ValueError):
        reported = None
    if reported is None or sorted(expected_breaches, key=str) != sorted(reported, key=str):
        issues.append('portfolio_allocation: issuer-limit breaches differ from independent recomputation')
    totals = {}
    for h in fresh['holdings']:
        if h.get('allocation_percentage') is not None:
            totals[str(h['portfolio_id'])] = totals.get(str(h['portfolio_id']), Decimal(0)) + Decimal(str(h['allocation_percentage']))
    if {k: Decimal(v) for k, v in portfolio['listed_allocation_pct'].items()} != totals:
        issues.append('portfolio_allocation: allocation totals differ from independent recomputation')
    incomplete = sorted(k for k, v in totals.items() if v != Decimal(100))
    if portfolio['incomplete_portfolios'] != incomplete: issues.append('portfolio_allocation: completeness summary differs from recomputed totals')
    present = set().union(*(h.keys() for h in fresh['holdings'])) if fresh['holdings'] else set()
    if portfolio['missing_decision_fields'] != [f for f in REQUIRED_DECISION_FIELDS if f not in present]:
        issues.append('portfolio_allocation: missing-field disclosure differs from source columns')
    compliance = findings['compliance_policy']
    must_review = bool(decision_requested or escalated or unavailable or expected_breaches or incomplete or portfolio['missing_decision_fields'])
    if compliance.get('automatic_approval_permitted') is not False or (must_review and compliance.get('human_signoff_required') is not True):
        issues.append('compliance_policy: sign-off decision contradicts recomputed findings')
    if not checked:
        issues.append('No owned risk or holding values were available to verify; no specialist conclusion is verified.')
    return {'verified': not issues, 'checks_recomputed': checked, 'issues': issues}


def critic(findings, verification, handoff, answer):
    issues = []
    if not verification['verified']: issues.append('Specialist findings failed independent verification.')
    compliance = findings['compliance_policy']
    if compliance['human_signoff_required'] and not (handoff or {}).get('required'):
        issues.append('Findings require human sign-off but no human-review handoff is set.')
    if compliance['automatic_approval_permitted']: issues.append('Automatic approval must never be permitted.')
    match = APPROVAL_LANGUAGE.search(answer)
    if match: issues.append(f'Answer contains approval language: "{match.group(0)}".')
    for gap in findings['portfolio_allocation']['missing_decision_fields']:
        if gap.replace('_', ' ') not in answer.lower(): issues.append(f'Missing decision field "{gap}" is not disclosed in the answer.')
    return {'verdict': 'inconsistent' if issues else 'consistent', 'issues': issues}


def section(findings, verification):
    risk, portfolio, compliance = (findings[r] for r in ROLES)
    lines = ['Specialist review (deterministic rules, no model call; advisory only)',
             f"- Risk & stress: {len(risk['classifications'])} assessment(s); mandatory escalation: {', '.join(risk['escalations']) or 'none'}."]
    if risk['assets_missing_dimensions']:
        lines.append('- Risk dimensions assessed for other assets but not for: ' + '; '.join(f"{a}: {', '.join(map(str, d))}" for a, d in risk['assets_missing_dimensions'].items()) + '.')
    lines.append(f"- Assessment dates range {risk['assessment_dates']['oldest']} to {risk['assessment_dates']['newest']}; no policy refresh interval is verified, so currency of assessment needs human confirmation.")
    lines.append(f"- Portfolio & allocation: {len(portfolio['breaches'])} of {len(portfolio['checks'])} holding(s) exceed the issuer limit. Listed allocation by portfolio: "
                 + ', '.join(f'{k}: {v}%' for k, v in portfolio['listed_allocation_pct'].items()) + '.')
    if portfolio['missing_decision_fields']:
        lines.append('- Data gaps: ' + ', '.join(f.replace('_', ' ') for f in portfolio['missing_decision_fields']) + ' not supplied.')
    lines.append('- Compliance & policy: ' + ('human sign-off required; ' if compliance['human_signoff_required'] else '')
                 + 'automatic approval is not permitted. Unreconciled policy conflicts: ' + ' '.join(c['detail'] for c in compliance['policy_conflicts']))
    lines.append(f"- Independent verification: {verification['checks_recomputed']} value(s) recomputed; "
                 + ('all matched.' if verification['verified'] else 'mismatches: ' + '; '.join(verification['issues'])))
    return '\n'.join(lines)


def review(owner, fetch, *, decision_requested):
    """Run specialists then verification. Critic runs after the answer is assembled."""
    first = _fetch(fetch, owner)
    risk = risk_specialist(first['risk'])
    portfolio = portfolio_specialist(first['holdings'], first['portfolios'])
    findings = {'risk_stress': risk, 'portfolio_allocation': portfolio,
                'compliance_policy': compliance_specialist(decision_requested, risk, portfolio)}
    verification = verify(findings, _fetch(fetch, owner), decision_requested=decision_requested)
    return findings, verification


def audit(findings, verification, criticism):
    return {'verified': verification['verified'] and criticism['verdict'] == 'consistent', 'mode': MODE,
            'model_calls': 0, 'roles': list(ROLES),
            'executions': {'specialist': len(ROLES), 'verify': 1, 'critic': 1},
            'verification': verification, 'critic': criticism,
            'human_signoff_required': findings['compliance_policy']['human_signoff_required'],
            'escalations': findings['risk_stress']['escalations'],
            'issuer_limit_breaches': len(findings['portfolio_allocation']['breaches']),
            'missing_decision_fields': findings['portfolio_allocation']['missing_decision_fields'],
            'limitation': 'Deterministic rule roles over the educational snapshot; not the LLM Investment Board graph.'}
