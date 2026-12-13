"""Hypothetical concentration optimization; no expected returns are manufactured."""
from decimal import Decimal
import numpy as np
from .resolver import decimal_number, MetricResolutionError


def minimize(*args, **kwargs):
    """scipy.optimize.minimize, imported on first use (scipy costs memory at startup)."""
    from scipy.optimize import minimize as _minimize
    return _minimize(*args, **kwargs)

POLICIES={'conservative':{'cash':40.,'issuer_cap':35.},'balanced':{'cash':20.,'issuer_cap':45.},'aggressive':{'cash':10.,'issuer_cap':60.}}

def exposure(holdings):
    equity=[decimal_number(h['weight'])/100 for h in holdings if h.get('document_id')]
    return {'issuer_hhi':float(sum((w*w for w in equity),Decimal(0))),
        'max_issuer_pct':float(max(equity,default=Decimal(0))*100),
        'cash_pct':float(sum((decimal_number(h['weight']) for h in holdings if not h.get('document_id')),Decimal(0)))}

def optimize(holdings, preference='all'):
    if not holdings: return {'available':False,'reason':'Provide hypothetical holdings summing to 100%; no holdings were inferred.'}
    if abs(sum(decimal_number(h['weight']) for h in holdings)-100)>Decimal('0.000001'):
        raise MetricResolutionError('Holdings must total 100%')
    equities=[h for h in holdings if h.get('document_id')];n=len(equities)
    if not n: raise MetricResolutionError('At least one evidenced equity is required')
    current=exposure(holdings);scenarios=[]
    for name,policy in POLICIES.items():
        if preference!='all' and preference!=name: continue
        cash,cap=policy['cash']/100,policy['issuer_cap']/100
        if n*cap < 1-cash-1e-9:
            scenarios.append({'name':name,'feasible':False,'reason':'Selected issuer count cannot satisfy the policy cap and cash target.','policy':policy});continue
        result=minimize(lambda w:float(np.dot(w,w)),np.full(n,(1-cash)/n),method='SLSQP',bounds=[(0,cap)]*n,
            constraints=[{'type':'eq','fun':lambda w:float(w.sum()-(1-cash))}],options={'ftol':1e-12,'maxiter':100})
        weights=[{**h,'weight':float(w*100)} for h,w in zip(equities,result.x)]+[{'label':'Cash','document_id':None,'weight':cash*100}]
        feasible=bool(result.success and abs(sum(h['weight'] for h in weights)-100)<1e-6 and all(h['weight']<=cap*100+1e-6 for h in weights if h['document_id']))
        old={h.get('document_id'):h['weight'] for h in holdings}
        scenarios.append({'name':name,'feasible':feasible,'policy':policy,'holdings':weights if feasible else [],
            'before':current,'after':exposure(weights) if feasible else None,'turnover_pct':sum(abs(h['weight']-old.get(h.get('document_id'),0)) for h in weights)/2,
            'solver':{'name':'SLSQP','iterations':int(result.nit),'message':str(result.message),'objective':float(result.fun)}})
    return {'available':True,'objective':'Minimize squared issuer weights (concentration), long-only; fixed cash and issuer caps.',
        'assumptions':'Policy cash targets and caps are illustrative user-reviewable assumptions, not forecasts. No expected returns, volatility or correlations are assumed.',
        'current':holdings,'scenarios':scenarios}
