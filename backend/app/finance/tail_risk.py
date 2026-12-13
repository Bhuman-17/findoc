"""Historical tail returns using reviewed FinanceToolkit methodology, not its SDK.

Method: historic VaR is the linear lower-tail quantile; historic CVaR is the
sample mean at/below that threshold. Independent FinDoc implementation reuses
the governed weekly return matrix. No provider, forecast or risk-free rate.
Upstream review: fd2e313e8c287ac907900ff20af586330ccd9564 (MIT).
"""
from datetime import date
import math
import numpy as np


def historical_tail_risk(history):
    if not history.get('available'):
        return {'available':False,'reason':'Validated adjusted weekly history is unavailable.'}
    rows=history.get('series',[])
    try:
        dates=[date.fromisoformat(r['date']) for r in rows]
        if len(rows)<105 or any(b<=a or (b-a).days<3 for a,b in zip(dates,dates[1:])):
            raise ValueError('At least 105 ordered weekly prices are required; duplicates/daily intervals are not accepted.')
        if history.get('as_of')!=rows[-1]['date']:
            raise ValueError('History date does not match the last observation.')
        if any(isinstance(r['adjusted_close'],bool) or not math.isfinite(float(r['adjusted_close'])) or float(r['adjusted_close'])<=0 for r in rows):
            raise ValueError('Positive finite adjusted prices are required.')
        from app.finance.market_analysis import return_matrix
        _,matrix,common_dates=return_matrix({'available':True,'histories':[history]})
        returns=matrix[:,0]
        threshold=float(np.quantile(returns,0.05,method='linear'))
        tail=returns[returns<=threshold]
        expected_shortfall=float(np.mean(tail))
        worst=float(np.min(returns))
        if not all(math.isfinite(v) for v in (threshold,expected_shortfall,worst)):
            raise ValueError('Tail calculations were not finite.')
    except (ValueError,KeyError,TypeError,IndexError,ArithmeticError) as exc:
        return {'available':False,'reason':str(exc) if isinstance(exc,ValueError) else 'Weekly history failed tail-risk validation.'}
    return {'available':True,'symbol':history['symbol'],'as_of':common_dates[-1],
        'history_start':common_dates[0],'frequency':'weekly','confidence_level':0.95,
        'observations':len(returns),'tail_observations':len(tail),
        'excluded_gap_intervals':len(common_dates)-1-len(returns),
        'historical_var_95_pct':threshold*100,
        'expected_shortfall_95_pct':expected_shortfall*100,
        'worst_week_return_pct':worst*100,
        'method':'Weekly simple adjusted returns from the governed return matrix; linear 5th-percentile quantile; mean of returns at or below the quantile (including ties). Missing-week intervals excluded; no prices filled.',
        'units':{k:'% signed weekly return' for k in ('historical_var_95_pct','expected_shortfall_95_pct','worst_week_return_pct')},
        'limitations':['Signed returns: negative values are losses; positive values are gains in this sample.',
            'Historical 95% VaR and expected shortfall describe the observed weekly sample, not a forecast, guaranteed loss limit or daily risk estimate.',
            'Tail estimates depend on lookback, sample size, adjustment quality and excluded gaps; future losses may exceed observed losses.']}
