"""Concise interpretation of existing governed outputs; no new arithmetic."""
from copy import deepcopy


def statement_insights(report, *, entities=None, periods=None):
    from app.services.financial_answer import citations
    from app.investment.report import _category
    metrics=[m for s in report.get('financial_analysis',[]) if s.get('skill_id')=='statement-ratios' for m in s.get('metrics',[])
        if {'entity','period','scope','metric','value'}.issubset(m)]
    if entities:metrics=[m for m in metrics if m['entity'] in entities]
    if periods:metrics=[m for m in metrics if m['period'] in periods]
    result=[];seen=set()
    for m in metrics:
        key=(m['entity'],m['period'],m['scope'],m['metric'])
        if key in seen:continue
        seen.add(key);message=None
        if m['metric']=='Cash conversion (CFO / net income)':
            inputs={_category(v['metricId']):v['value'] for v in m.get('inputs',[])}
            if inputs.get('profit',0)>0 and 'cash_flow' in inputs:
                message=('Operating cash flow exceeds reported net income; assess whether working-capital releases or non-cash charges explain the conversion.' if inputs['cash_flow']>inputs['profit'] else
                    'Operating cash flow is below reported net income; inspect receivables, inventory and other accruals before treating earnings as cash available.')
        elif m['metric']=='Revenue growth':
            message='Reported revenue declined; examine volume, pricing and perimeter disclosures before assigning a cause.' if m['value']<0 else 'Reported revenue increased; confirm whether operating cash generation and margins support that growth before extrapolating it.'
        if message:
            result.append({'entity':m['entity'],'period':m['period'],'scope':m['scope'],
                'text':f"{m['entity']} ({m['period']}, {m['scope']}): {message} {citations(m.get('evidence',[]),report)}",
                'evidence':deepcopy(m.get('evidence',[])),'basis_metric':m['metric']})
    return result[:10]


def report_insights(report):
    latest={}
    for s in report.get('financial_analysis',[]):
        for m in s.get('metrics',[]):
            if m.get('entity') and m.get('period'):latest[m['entity']]=max(latest.get(m['entity'],''),m['period'])
    rows=statement_insights(report)
    result=[r for r in rows if r['period']==latest.get(r['entity'])]
    v=report.get('valuation') or {};p=report.get('portfolio_risk') or {}
    if v.get('available') and {'company','enterprise_value','equity_value','currency','unit','assumptions'}.issubset(v) and {'discount_rate_pct','terminal_growth_pct'}.issubset(v['assumptions']):
        a=v['assumptions']
        result.append({'text':f"{v['company']}: this user-assumption scenario gives enterprise value {v['enterprise_value']:,.2f} and equity value {v['equity_value']:,.2f} {v['currency']} {v['unit']}. WACC is {a['discount_rate_pct']}% and terminal growth is {a['terminal_growth_pct']}%; compare the supplied sensitivity cases before relying on the base case. This is scenario output, not a verified market fair value.",
            'evidence':[],'basis_metric':'Explicit-assumption DCF'})
    if p.get('available') and {'historical_var_95_pct','expected_shortfall_95_pct','observations','as_of'}.issubset(p):
        result.append({'text':f"The explicitly weighted portfolio has historical weekly 95% VaR {p['historical_var_95_pct']:.2f}% and expected shortfall {p['expected_shortfall_95_pct']:.2f}% signed return over {p['observations']} aligned observations through {p['as_of']}. Compare tail losses with your liquidity needs; these are sample statistics, not guaranteed loss limits.",
            'evidence':[],'basis_metric':'Historical portfolio tail risk'})
    return result
