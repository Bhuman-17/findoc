"""Bounded financial concepts and owned saved-calculation follow-ups; no model calls."""
from copy import deepcopy
import re

CONCEPTS = {
    'value at risk': 'Historical 95% value at risk is the fifth percentile of the observed return sample: approximately 5% of sample returns were at or below that threshold. Negative signed returns mean losses. It is not a forecast or a guaranteed maximum loss.',
    'expected shortfall': 'Historical expected shortfall (CVaR) averages sample returns at or below the selected VaR threshold. It describes the observed tail rather than predicting a worst possible loss.',
    'sharpe': 'The Sharpe ratio compares average excess return with return volatility. FinDoc requires an explicit risk-free rate, uses compatible weekly returns and annualises the ratio; it is unavailable when volatility is zero.',
    'fcff': 'Free cash flow to the firm is cash available to all capital providers, paired with WACC in enterprise valuation. It differs from free cash flow to equity, which is paired with cost of equity. EBIT or net profit is not automatically free cash flow.',
    'wacc': 'Weighted average cost of capital is the discount rate for cash flows to all capital providers. In FinDoc DCF it is an explicit user assumption and must exceed terminal growth; it is not inferred from a stock chart.',
    'dcf': 'Discounted cash flow values explicit assumed future cash flows and a terminal value at a matching discount rate. FinDoc exposes a DCF / Valuation workspace with revenue, FCFF margin, growth, WACC, cash, debt and sensitivity inputs; no company forecast is silently inserted.',
}


def direct_portfolio_query(query):
    """Reuse canonical issuer/percentage parsing; no allocation/strategy inference."""
    if not (re.search(r'\b(?:historical|weekly)\b',query,re.I) and re.search(r'\bportfolio\b',query,re.I)
            and re.search(r'\b(?:risk|var|volatility|shortfall)\b',query,re.I)):
        return None
    if re.search(r'\b(?:buy|sell|invest\w*|rebalance|allocat\w*|recommend\w*)\b',query,re.I):
        return None
    from app.investment.request_binding import explicit_inputs, explicit_weights
    symbols, _, ambiguous=explicit_inputs(query)
    if ambiguous or not symbols:
        return None
    try:weights=explicit_weights(query,symbols)
    except ValueError:return None  # Existing clarification routing handles ambiguous holdings.
    if not weights:
        return None
    risk_free=re.search(r'\brisk[- ]free(?: rate)?\s*(?:of|=|:)?\s*(-?\d+(?:\.\d+)?)\s*%',query,re.I)
    return {'preferences':{'symbols':symbols,'weights':weights,'history_source':'auto','lookback_years':5},
        'assumptions':{'weights':weights,'annual_risk_free_rate_pct':float(risk_free.group(1)) if risk_free else None}}


def explain_concept(query: str) -> str | None:
    from app.services.financial_methods import explain_method
    method=explain_method(query)
    if method:return method
    if not re.match(r'^\s*(?:what (?:is|does)|explain|define|how (?:does|is))\b',query,re.I):
        return None
    if re.search(r'\b(?:its?|their|this|that|selected|report|company|Suzlon|Tata|TCS)\b',query,re.I):
        return None
    for term, explanation in CONCEPTS.items():
        if re.search(r'\b'+re.escape(term)+r'\b',query,re.I):
            return explanation
    if re.search(r'\bvar\b',query,re.I):
        return CONCEPTS['value at risk']
    return None


def saved_source_scope_notice(query, messages, scope_mode):
    """Never rewrite saved public evidence as facts in a restricted report scope."""
    if str(scope_mode).upper() not in ('CURRENT','COMPARE','ALL'):
        return None
    last=next((m for m in reversed(messages[-12:]) if m.get('role')=='assistant'),{})
    audit=((last.get('payload') or {}).get('audit') or {})
    if audit.get('scope_mode')!='AUTO' or not (audit.get('public_symbols') or audit.get('news_subject')):
        return None
    if not re.search(r'\b(?:its?|their|those|these|both|that|everything)\b',query,re.I):
        return None
    if re.search(r'\b(?:uploaded|attached|selected report|these reports)\b',query,re.I):
        return None
    return ('The preceding analysis uses public company evidence, while the current source setting restricts this question to uploaded reports. '
        'Choose Smart Context to continue that public analysis, or name the selected report and metric for a report-only answer. '
        'The source restriction has been preserved; no public values were substituted into the selected reports.')


def saved_analytics_followup(query, messages):
    if not re.search(r'\b(?:explain|summari[sz]e|assumptions?|this|that|sensitivity|valuation|portfolio risk|chart|graph)\b',query,re.I):
        return None
    last=next((m for m in reversed(messages[-12:]) if m.get('role')=='assistant'),{})
    payload=last.get('payload') or {}
    if (payload.get('audit') or {}).get('research_kind')!='saved-local-analytics':
        return None
    report=deepcopy(payload.get('financial_report') or {})
    if not report:
        return None
    valuation=report.get('valuation') or {}
    risk=report.get('portfolio_risk') or {}
    if valuation:
        a=valuation['assumptions']
        answer=(f"This is the saved '{valuation['assumption_label']}' scenario for {valuation['company']}, not an independently verified fair value. "
            f"Enterprise value is {valuation['enterprise_value']:,.3f} {valuation['currency']} {valuation['unit']}; adding assumed cash and subtracting assumed debt gives equity value {valuation['equity_value']:,.3f}. "
            f"The user entered revenue growth {a['revenue_growth_pct']}%, FCFF margin {a['fcff_margin_pct']}%, WACC {a['discount_rate_pct']}% and terminal growth {a['terminal_growth_pct']}%. "
            'Sensitivity varies only the explicitly entered WACC and terminal-growth assumptions. No new company data or forecasts were retrieved.')
    elif risk:
        answer=(f"The saved portfolio uses {risk['observations']} aligned weekly returns through {risk['as_of']}. "
            f"Its historical 95% VaR is {risk['historical_var_95_pct']:.3f}% and expected shortfall is {risk['expected_shortfall_95_pct']:.3f}% signed weekly return. "
            'Explicit target weights imply weekly rebalancing. Cash earns zero; missing-week intervals are excluded. These estimates are historical, not guaranteed loss limits.')
    else:
        answer='The saved statement ratios use the displayed source inputs and matching company, period, scope, currency and scale. Unavailable disclosures are not adverse findings. Review each formula and its source pages before drawing conclusions.'
    report['conclusion']=answer
    return report


def news_followup(query, messages):
    last=next((m for m in reversed(messages[-12:]) if m.get('role')=='assistant'),{})
    payload=last.get('payload') or {};audit=payload.get('audit') or {}
    ordinary=re.search(r'\b(?:affect|impact|risks?|implications?|announcements?|developments?)\b',query,re.I)
    news_summary=audit.get('news_subject') and re.search(r'\b(?:summari[sz]e|explain)\b',query,re.I)
    if not ordinary and not news_summary:return None
    if re.search(r'\b(?:latest|refresh|search again|new search)\b',query,re.I):return None
    # A question about the user's own report/document is never a news follow-up,
    # even right after a news answer ("What are the risks in the report?").
    if re.search(r'\b(?:report|document|pdf|upload\w*|attached|annual report|financial statements?|balance sheet|'
                 r'income statement|cash[- ]flow statement|notes? to (?:the )?accounts|page \d+|this file|my file)\b',query,re.I):return None
    if audit.get('scope_mode')!='AUTO' or not (audit.get('public_symbols') or audit.get('news_subject')) or not payload.get('financial_report'):
        return None
    from app.services.financial_intelligence import research_symbols
    explicit=research_symbols(query)
    if explicit and not set(explicit).issubset(audit.get('public_symbols',[])):
        return None
    from app.services.news_intent import news_intent
    requested=news_intent(query)
    if requested and requested.get('key') != (audit.get('news_subject') or {}).get('key'):
        return None
    report=deepcopy(payload.get('financial_report') or {})
    if not report.get('news'):
        if audit.get('research_kind')!='news':return None
        report['conclusion']+=' There are no verified articles in the preceding result from which to assess those financial effects. No new search was run.'
        return {'financial_report':report,'symbols':audit.get('public_symbols',[]),'news_subject':audit.get('news_subject')}
    from app.data.news_quality import financial_relevance
    report['conclusion']=' '.join(', '.join(s.get('symbols') or [s.get('symbol','Company')])+': '+
        s['title']+'. '+s.get('financial_relevance',financial_relevance(s))+f' [P{i}]' for i,s in enumerate(report['news'][:3],1))
    report['conclusion']+=' These are conditional financial considerations from the preceding dated news, not quantified effects or new audited figures. No new search was run.'
    return {'financial_report':report,'symbols':audit.get('public_symbols',[]),'news_subject':audit.get('news_subject')}
