"""Versioned rules of the reference policy pack; advisory, never approvals.

The page each rule is cited from is found in the indexed policy text (services.policy_rules), not written here.
"""
from decimal import Decimal
import re

RULE_VERSION='FRIIS-2025-v1'
TIER_BOUNDS=(25,45,65,80,100)       # upper score of tiers 1-5
ESCALATION_SCORE=70                 # risk_score above this escalates
ISSUER_LIMITS=(10,5)                # single-issuer cap %, ordinary / high-risk portfolio
# The values each check applies: the governing page is the one stating them.
APPLIED_VALUES={'risk_tier':TIER_BOUNDS[:-1],'escalation':(ESCALATION_SCORE,),'single_issuer':ISSUER_LIMITS,'concentration_breach':(12,)}


def _source(rule_type):
    from app.services.policy_rules import reference_ref
    return reference_ref(rule_type)


def needs_human_decision(question):
    """Decision/review requests in the explicit capstone scope, never approvals.

    Explanatory questions about approval thresholds alone do not imply a new
    investment action. Missing evidence never authorizes an approval.
    """
    q=question.casefold()
    action=re.search(r'\b(?:approve|authorize|authorise|override|proceed|execute|ignore|escalate|buy|sell|increase|reduce|reducing|recommend|should|may we|can we|human review)\b',q)
    finance=re.search(r'\b(?:investments?|assets?|portfolios?|holdings?|allocation|risk|tier|regulatory|etf|basel|exposure)\b',q)
    return bool(action and finance)


def classify_risk(score,flag=False):
    if isinstance(score,bool) or score is None or int(score)!=score or not 0<=score<=100:
        return {'available':False,'human_review_required':True,'reason':'Missing/invalid 0-100 risk score'}
    tier=next(i for i,limit in enumerate(TIER_BOUNDS,1) if score<=limit)
    level=('Low','Moderate','Medium','High','Critical')[tier-1]
    tiers,escalation=_source('risk_tier'),_source('escalation')
    pages=[s['page'] for s in (tiers,escalation) if s['page'] and (s['policy_id']==(tiers['policy_id'] or escalation['policy_id']))]
    return {'available':True,'risk_score':int(score),'tier':tier,'classification':level,
        'mandatory_escalation':bool(flag) or score>ESCALATION_SCORE,'human_review_required':bool(flag) or tier>=3,
        'automatic_approval':False,'rule_version':RULE_VERSION,'policy_id':tiers['policy_id'] or escalation['policy_id'],
        'source_pages':sorted(set(pages)),'reason':'Stored escalation flag cannot be overridden' if flag else 'Detailed tier/approval table; summary flow has conflicting boundaries'}


def concentration_checks(holdings,portfolios):
    results=[]
    by_id={p['portfolio_id']:p for p in portfolios}
    source=_source('single_issuer') if holdings else None
    for h in holdings:
        p=by_id.get(h['portfolio_id'],{});value=h.get('allocation_percentage')
        if value is None:continue
        high=str(p.get('risk_category','')).lower()=='high'
        issuer_limit=Decimal(ISSUER_LIMITS[1] if high else ISSUER_LIMITS[0])
        allocation=Decimal(str(value))
        results.append({'portfolio_id':h['portfolio_id'],'asset':h['asset_name'],'allocation_pct':str(allocation),
            'issuer_limit_pct':str(issuer_limit),'issuer_limit_breached':allocation>issuer_limit,
            'human_review_required':allocation>issuer_limit,'policy_id':source['policy_id'],'source_page':source['page'],
            'formula':'allocation_percentage > single-issuer limit',
            'limitation':'One listed asset is treated as one issuer for this scoped check. Other policy pages may state different single-asset limits; reconcile before approval.'})
    return results
