"""Historical Indian-equity scenarios. No prices, returns or holdings are invented."""
from datetime import date
import math
import hashlib
import json
import numpy as np
from app.finance.portfolio import POLICIES
from app.data.market_data import weekly_history, company_fundamentals, DOC_URL
from app.investment.universe import UNIVERSE, canonical_symbol


def minimize(*args, **kwargs):
    """scipy.optimize.minimize, imported on first use (scipy costs memory at startup)."""
    from scipy.optimize import minimize as _minimize
    return _minimize(*args, **kwargs)


def histories(preferences: dict) -> dict:
    symbols=[canonical_symbol(s) for s in preferences['symbols']]
    rows=[weekly_history(s,preferences.get('lookback_years',5),preferences.get('history_source','provider')) for s in symbols]
    missing=[r['symbol'] for r in rows if not r.get('available')]
    return {'available':not missing,'histories':rows,'missing_symbols':missing,
            'limitations':list(dict.fromkeys([text for row in rows for text in row.get('limitations',[])]+[r.get('reason','History unavailable') for r in rows if not r.get('available')]))}



def snapshot_fingerprint(snapshot):
    return hashlib.sha256(json.dumps(snapshot.get('histories',[]),sort_keys=True,separators=(',',':'),allow_nan=False).encode()).hexdigest()


def selected_snapshot(preferences,snapshot=None):
    if snapshot is None:snapshot=histories(preferences)
    if [h.get('symbol') for h in snapshot.get('histories',[])]!=[canonical_symbol(s) for s in preferences['symbols']]:raise ValueError('History snapshot does not match the selected company boundary.')
    return snapshot


def return_matrix(snapshot: dict) -> tuple[list[str], np.ndarray, list[str]]:
    if not snapshot.get('available'):raise ValueError('Every selected company needs valid history; no asset was silently substituted.')
    rows=snapshot['histories'];symbols=[r['symbol'] for r in rows]
    prices={r['symbol']:{p['date']:float(p['adjusted_close']) for p in r['series']} for r in rows}
    dates=sorted(set.intersection(*(set(v) for v in prices.values())))
    if len(dates)<105:raise ValueError('At least 104 common weekly returns are required for covariance.')
    # Exclude intervals with missing weeks rather than filling prices or counting
    # a multi-week price change as one weekly observation (e.g. holiday gaps).
    weekly_intervals=np.array([(date.fromisoformat(b)-date.fromisoformat(a)).days<=10 for a,b in zip(dates,dates[1:])])
    values=np.array([[prices[s][d] for s in symbols] for d in dates],dtype=float)
    if not np.isfinite(values).all() or (values<=0).any():raise ValueError('History contains invalid prices.')
    returns=(values[1:]/values[:-1]-1)[weekly_intervals]
    if len(returns)<104:raise ValueError('At least 104 aligned weekly returns are required after excluding missing-week intervals.')
    if not np.isfinite(returns).all():raise ValueError('Non-finite historical returns.')
    return symbols,returns,dates


def history_observation(preferences: dict, *, workspace='investment_board', role='market') -> dict:
    snapshot=histories(preferences);records=[]
    for h in snapshot['histories']:
        if h.get('available'):
            records.append({'entity':h['entity'],'symbol':h['symbol'],'metricId':'Weekly adjusted close','value':h['last_adjusted_close'],
                            'unit':h.get('currency','Currency not verified'),'period':h['as_of'],
                            'scope':'market_reference','status':'observed',
                            'definition':'Provider-adjusted weekly close; not an audited financial-statement metric.',
                            'evidence':[{'symbol':h['symbol'],'source':h['source'],'url':h.get('url',DOC_URL),'exchange':h.get('exchange','BSE'),'provider_symbol':h.get('provider_symbol'),'as_of':h['as_of'],'fetched_at':h['fetched_at']}]})
    from app.skills.registry import invoke
    skills=[invoke(skill_id,h,workspace=workspace,role=role,tool_id='market_history')
            for h in snapshot['histories'] for skill_id in ('weekly-technicals','historical-tail-risk')]
    return {**snapshot,'history_fingerprint':snapshot_fingerprint(snapshot),'records':records,
        'skill_results':skills,
        'technical_observations':[s['output'] if s['available'] else {'available':False,'reason':'; '.join(s['limitations'])} for s in skills if s['skill_id']=='weekly-technicals'],
        'limitations':snapshot['limitations']+[
        'Adjusted weekly reference data for the explicitly recorded exchange; not an intraday executable quote.',
        'Universe membership and theme tags do not establish investment suitability.']}


def fundamentals_observation(preferences: dict, uploaded: dict | None = None) -> dict:
    from app.investment.report_sources import company_report
    uploaded=uploaded or {}
    loader=company_report if preferences.get('fundamentals_source','provider')=='public_reports' else company_fundamentals
    pending=[s for s in preferences['symbols'] if s not in uploaded]
    if preferences.get('fundamentals_source','provider')=='public_reports' and len(pending)>1:
        # Independent public issuers can download/parse concurrently; provider
        # mode retains its existing quota-aware sequence. Input order is stable.
        from concurrent.futures import ThreadPoolExecutor
        # FILINGS_FETCH_WORKERS: 3 locally (a cold 5-company Board run spent 97 s with 2); the 512 MB Render image
        # sets 1, because each annual-report PDF parse peaks at about +115 MB (measured 2026-11-13).
        import os
        workers=max(1,int(os.getenv('FILINGS_FETCH_WORKERS','3') or 3))
        with ThreadPoolExecutor(max_workers=min(workers,len(pending))) as pool:
            fetched=dict(zip(pending,pool.map(loader,pending)))
        observations=[uploaded[s] if s in uploaded else fetched[s] for s in preferences['symbols']]
    else:observations=[uploaded[s] if s in uploaded else loader(s) for s in preferences['symbols']]
    records=[r for obs in observations for r in obs.get('records',[])]
    from app.services.analytics_service import statement_skills
    return statement_skills({'available':bool(records),'records':records,'companies':observations,
            'limitations':list(dict.fromkeys([text for obs in observations for text in obs.get('limitations',[])]+[obs.get('symbol','Company')+': '+obs.get('reason','Financial statements unavailable') for obs in observations if not obs.get('available')]))},
            workspace='investment_board',role='fundamental')


def risk_observation(preferences: dict, history_snapshot: dict | None = None) -> dict:
    snap=selected_snapshot(preferences,history_snapshot)
    try:symbols,r,dates=return_matrix(snap)
    except ValueError as exc:return {'available':False,'reason':str(exc),'limitations':snap.get('limitations',[])}
    covariance=np.atleast_2d(np.cov(r,rowvar=False,ddof=1))*52
    vol=np.sqrt(np.maximum(np.diag(covariance),0))
    from app.services.analytics_service import portfolio_analysis
    explicit=preferences.get('weights') or {}
    portfolio_skill=portfolio_analysis(preferences,{'weights':explicit,'annual_risk_free_rate_pct':preferences.get('annual_risk_free_rate_pct')},workspace='investment_board',role='risk',snapshot=snap) if explicit else None
    return {'available':True,'history_fingerprint':snapshot_fingerprint(snap),'symbols':symbols,'annualised_volatility_pct':{s:float(v*100) for s,v in zip(symbols,vol)},
            'skill_results':[portfolio_skill] if portfolio_skill else [],
            'annualised_covariance':covariance.tolist(),'observations':len(r),'excluded_gap_intervals':len(dates)-1-len(r),'first_date':dates[0],'as_of':dates[-1],
            'sectors':{s:UNIVERSE[s]['sector'] for s in symbols},
            'method':'Sample covariance of aligned weekly simple adjusted returns, annualised by 52; missing-week intervals excluded, no prices filled.',
            'limitations':['Historical covariance/volatility may not persist.','Sector shortlist can retain substantial sector concentration.']}


def allocations(preferences: dict, risk_preference: str='balanced', history_snapshot: dict | None = None) -> dict:
    snap=selected_snapshot(preferences,history_snapshot)
    try:symbols,r,dates=return_matrix(snap)
    except ValueError as exc:return {'available':False,'reason':str(exc),'limitations':snap.get('limitations',[])}
    if len(symbols)==1:return single_stock_projection(preferences,snap,symbols,r,dates)
    n=len(symbols);weekly_mean=r.mean(axis=0);annual_mean=weekly_mean*52
    covariance=np.atleast_2d(np.cov(r,rowvar=False,ddof=1))*52
    if not np.isfinite(covariance).all():return {'available':False,'reason':'Invalid covariance matrix.'}
    years=preferences.get('horizon_months',36)/12
    original=preferences.get('weights') or {}
    baseline={s:float(original.get(s,0)) for s in symbols} if original else {s:100/n for s in symbols}
    baseline['CASH']=float(original.get('CASH',0)) if original else 0
    before_hhi=sum((baseline[s]/100)**2 for s in symbols)
    scenarios=[]
    for name,policy in POLICIES.items():
        if risk_preference!='all' and name!=risk_preference:continue
        cash=policy['cash']/100;cap=policy['issuer_cap']/100
        if n*cap<1-cash-1e-9:
            scenarios.append({'name':name,'feasible':False,'reason':'Selected issuer count cannot satisfy the cash target and issuer cap.','policy':policy});continue
        tradeoff={'conservative':0.0,'balanced':0.1,'aggressive':0.3}[name]
        result=minimize(lambda w:float(w@covariance@w-tradeoff*(w@annual_mean)),np.full(n,(1-cash)/n),method='SLSQP',
            bounds=[(0,cap)]*n,constraints=[{'type':'eq','fun':lambda w:float(w.sum()-(1-cash))}],options={'ftol':1e-12,'maxiter':200})
        w=result.x
        feasible=bool(result.success and np.isfinite(w).all() and abs(w.sum()+cash-1)<1e-7 and (w>=-1e-8).all() and (w<=cap+1e-8).all())
        if not feasible:
            scenarios.append({'name':name,'feasible':False,'reason':'Solver could not satisfy all constraints.','policy':policy});continue
        weekly_portfolio_mean=float(w@weekly_mean)
        exponent=math.log1p(weekly_portfolio_mean)*52*years if weekly_portfolio_mean>-1 else float('inf')
        if not math.isfinite(exponent) or abs(exponent)>50:
            scenarios.append({'name':name,'feasible':False,'reason':'Historical-return extrapolation is numerically unstable.','policy':policy});continue
        estimate=math.expm1(exponent);variance=max(0,float(w@covariance@w))
        holdings=[{'symbol':s,'document_id':None,'label':UNIVERSE[s]['name'],'weight':float(weight*100)} for s,weight in zip(symbols,w)]
        holdings.append({'symbol':'CASH','document_id':None,'label':'Cash','weight':cash*100})
        amount=preferences.get('investment_amount')
        scenarios.append({'name':name,'feasible':True,'policy':policy,'holdings':holdings,
            'before':{'issuer_hhi':before_hhi},'after':{'issuer_hhi':float(w@w)},
            'turnover_pct':sum(abs(h['weight']-baseline[h['symbol']]) for h in holdings)/2,
            'solver':{'name':'SLSQP','iterations':int(result.nit),'message':str(result.message),'objective':float(result.fun)},
            'estimate_basis':{'weighted_mean_weekly_return_pct':weekly_portfolio_mean*100,'period_weeks':52*years,'observations':len(r),'history_start':dates[0],'history_end':dates[-1],'excluded_gap_intervals':len(dates)-1-len(r),'lookback_years_requested':preferences.get('lookback_years',5),'cash_return_pct':0,'fundamentals_used_in_return_estimate':False,'formula':'((1 + weighted mean weekly return) ** period weeks - 1) * 100'},
            'estimate_kind':'historical_illustration','is_forecast':False,'estimated_horizon_return_pct':estimate*100,'horizon_months':preferences.get('horizon_months',36),
            'annualised_volatility_pct':math.sqrt(variance)*100,
            'estimated_end_value_inr':float(amount*(1+estimate)) if amount is not None else None})
    return {'available':True,'history_fingerprint':snapshot_fingerprint(snap),'objective':'Historical mean/covariance scenarios under long-only cash targets and issuer caps.',
            'assumptions':'Weekly sample means/covariance are assumed to persist; constant target weights imply weekly rebalancing; cash earns zero; no costs, taxes or slippage. Estimates are not promised returns.',
            'baseline_type':'User-supplied hypothetical weights' if original else 'Illustrative equal-weight benchmark; not inferred user holdings',
            'history_sources':[{'symbol':h['symbol'],'source':h['source'],'url':h.get('url'),'exchange':h.get('exchange','BSE'),'provider_symbol':h.get('provider_symbol'),'as_of':h['as_of'],'sampling':h.get('sampling',h.get('interval')),'source_attempts':h.get('source_attempts',[])} for h in snap['histories']],
            'scenarios':scenarios,'currency':'INR','symbols':symbols,'history_start':dates[0],'as_of':dates[-1],'observations':len(r),'excluded_gap_intervals':len(dates)-1-len(r),
            'method':{'return_estimate':'((1 + weighted mean weekly simple return) ** (52 * horizon_months / 12) - 1) * 100',
                      'risk':'Sample weekly covariance times 52; sqrt(w.T @ covariance @ w).',
                      'objective':'Minimise annual variance minus preference coefficient times annual arithmetic mean; coefficients 0 / 0.1 / 0.3.'},
            'limitations':snap['limitations']+['Historical estimates are sensitive to lookback and survivorship/selection bias.',
                           'Missing-week intervals are excluded without filling prices; sample selection can affect estimates.','A longer horizon does not make returns certain.','Company statement/valuation evidence may be unavailable; price history is not a fundamental valuation.']}


def single_stock_projection(preferences,snapshot,symbols,returns,dates):
    """Illustrate the named holding, not a diversified recommendation or relaxed solver."""
    symbol=symbols[0];months=preferences.get('horizon_months',36);weeks=52*months/12
    explicit=preferences.get('weights') or {}
    weight=float(explicit.get(symbol,100))/100;cash=1-weight
    mean=float(returns[:,0].mean())*weight
    exponent=math.log1p(mean)*weeks if mean>-1 else float('inf')
    if not math.isfinite(exponent) or abs(exponent)>50:return {'available':False,'reason':'Historical extrapolation is numerically unstable.','scenarios':[]}
    change=math.expm1(exponent);amount=preferences.get('investment_amount')
    volatility=float(np.std(returns[:,0],ddof=1)*math.sqrt(52)*weight*100)
    scenario={'name':'Requested single-stock illustration','feasible':True,'analysis_type':'single_stock_projection',
        'policy':{'cash':cash*100,'issuer_cap':100,'basis':'Illustration of the requested stock and any explicit cash holding; diversified allocation policies are not applied.'},
        'holdings':[{'symbol':symbol,'document_id':None,'label':UNIVERSE[symbol]['name'],'weight':weight*100},{'symbol':'CASH','document_id':None,'label':'Cash','weight':cash*100}],
        'before':{'issuer_hhi':weight**2},'after':{'issuer_hhi':weight**2},'turnover_pct':0,
        'solver':{'name':'Historical projection','iterations':0,'message':'No allocation optimization: one named stock, no diversified portfolio recommendation.'},
        'estimate_kind':'historical_illustration','is_forecast':False,'estimated_horizon_return_pct':change*100,'estimated_end_value_inr':amount*(1+change) if amount is not None else None,
        'horizon_months':months,'annualised_volatility_pct':volatility,
        'estimate_basis':{'weighted_mean_weekly_return_pct':mean*100,'period_weeks':weeks,'observations':len(returns),'history_start':dates[0],'history_end':dates[-1],'excluded_gap_intervals':len(dates)-1-len(returns),'cash_return_pct':0,'fundamentals_used_in_return_estimate':False,'formula':'((1 + weighted mean weekly return) ** period weeks - 1) * 100'}}
    return {'available':True,'history_fingerprint':snapshot_fingerprint(snapshot),'analysis_type':'single_stock_projection','objective':'Illustrate the requested single-stock investment using its own historical adjusted returns.',
        'assumptions':'Past average weekly returns are assumed to repeat; cash earns zero; costs, taxes and slippage excluded. This is an illustration, not a recommended allocation or promised return.',
        'baseline_type':'Explicit user weights' if explicit else 'Illustration: the requested amount in the named stock; not inferred existing ownership.',
        'scenarios':[scenario],'currency':'INR','symbols':symbols,'history_start':dates[0],'as_of':dates[-1],'observations':len(returns),'excluded_gap_intervals':len(dates)-1-len(returns),
        'history_sources':[{k:h.get(k) for k in ('symbol','source','url','exchange','provider_symbol','as_of','source_attempts')} for h in snapshot['histories']],
        'method':{'return_estimate':'((1 + weighted mean weekly return) ** period weeks - 1) * 100'},
        'limitations':snapshot.get('limitations',[])+['Single-stock concentration can expose the entire invested amount to one company.','Historical averages are sensitive to lookback and do not predict the future.','A stock-history projection does not establish whether an investment is suitable or fairly priced.']}
