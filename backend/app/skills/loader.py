"""Lazy, fixed callable allowlist. No eval, downloaded scripts or dynamic paths."""


def load(skill_id):
    if skill_id == 'assumption-dcf':
        from app.finance.valuation import discounted_cash_flow
        return discounted_cash_flow
    if skill_id == 'portfolio-tail-risk':
        from app.finance.portfolio_risk import historical_portfolio_risk
        return historical_portfolio_risk
    if skill_id in ('statement-ratios', 'earnings-quality'):
        from app.finance.statement_analysis import statement_analysis, earnings_quality
        return statement_analysis if skill_id == 'statement-ratios' else earnings_quality
    if skill_id == 'historical-tail-risk':
        from app.finance.tail_risk import historical_tail_risk
        return historical_tail_risk
    if skill_id != 'weekly-technicals':
        raise ValueError('Unknown reviewed skill')
    from app.finance.research_skills import weekly_technicals
    return weekly_technicals
