"""Small reviewed methodology registry; no downloaded executable/runtime.

Methodology references: TraderMonty technical-analyst and market-news-analyst.
The local calculations operate only on validated FinDoc observations. No orders,
price targets, probability forecasts, broker connections or image inference.
"""
from datetime import date
import math
from statistics import mean

SKILLS = {
    'technical-analyst': {'roles':['market','risk'],'status':'adapted','source':'https://github.com/tradermonty/claude-trading-skills/tree/main/skills/technical-analyst',
        'requirements':'At least 50 consecutive weekly adjusted prices; no high/low/volume claims from close-only data.',
        'capabilities':['20/50-week moving averages','Wilder 14-week RSI','12/26/9-week MACD','historical maximum drawdown']},
    'market-news-analyst': {'roles':['market'],'status':'adapted_checklist_search_requires_configuration',
        'source':'https://github.com/tradermonty/claude-trading-skills/tree/main/skills/market-news-analyst',
        'requirements':'Configured search plus retrieved primary publisher content with dates; snippets are discovery, not audited facts.',
        'capabilities':['issuer/date/source separation','news is not audited statement evidence','no causal market-impact claim without matched evidence']},
    'position-sizer': {'roles':['portfolio'],'status':'not_enabled_missing_explicit_entry_stop_and_risk_inputs'},
    'portfolio-manager': {'roles':['portfolio'],'status':'not_installed_alpaca_dependency'},
    'market-breadth-analyzer': {'roles':['market'],'status':'not_installed_no_matching_indian_breadth_dataset'},
}


def weekly_technicals(history):
    if not history.get('available'):return {'available':False,'reason':'No validated history.'}
    rows=history.get('series',[])
    try:
        if any(isinstance(r['adjusted_close'],bool) for r in rows):raise ValueError()
        values=[float(r['adjusted_close']) for r in rows]
        dates=[date.fromisoformat(r['date']) for r in rows]
        if any(b<=a for a,b in zip(dates,dates[1:])):raise ValueError()
        if history.get('as_of') and history['as_of']!=rows[-1]['date']:raise ValueError()
        if len(values)<50 or not all(math.isfinite(v) and v>0 for v in values):raise ValueError()
        # Use the last consecutive weekly segment; never interpret a missing-week
        # interval as one week or fill a price to make an indicator available.
        start=max([i+1 for i,(a,b) in enumerate(zip(dates,dates[1:])) if not 3<=(b-a).days<=10],default=0)
        if len(values)-start<50:raise ValueError()
        values=values[start:]
    except (ValueError,KeyError,TypeError):return {'available':False,'reason':'At least 50 finite, positive, consecutive weekly observations are required.'}
    gains=[max(b-a,0) for a,b in zip(values,values[1:])];losses=[max(a-b,0) for a,b in zip(values,values[1:])]
    gain,loss=mean(gains[:14]),mean(losses[:14])
    for g,l in zip(gains[14:],losses[14:]):gain=(gain*13+g)/14;loss=(loss*13+l)/14
    rsi=100-100/(1+gain/loss) if loss else 100.0 if gain else None
    def ema(data,period):
        value=mean(data[:period]);out=[value];alpha=2/(period+1)
        for item in data[period:]:value=alpha*item+(1-alpha)*value;out.append(value)
        return out
    fast,slow=ema(values,12),ema(values,26)
    macd=[a-b for a,b in zip(fast[14:],slow)];signal=ema(macd,9)[-1]
    peak=values[0];drawdown=0
    for value in values:peak=max(peak,value);drawdown=min(drawdown,value/peak-1)
    result={'available':True,'symbol':history['symbol'],'as_of':rows[-1]['date'],'frequency':'weekly','observations':len(values),
        'sma_20_week':mean(values[-20:]),'sma_50_week':mean(values[-50:]),'rsi_14_week':rsi,
        'macd_12_26_week':macd[-1],'macd_signal_9_week':signal,'max_drawdown_pct':drawdown*100,
        'method':'SMA of adjusted weekly closes; Wilder RSI seeded from 14 changes; SMA-seeded EMA MACD (12/26/9); maximum peak-to-trough loss in the last consecutive segment.',
        'source':history.get('url'),'history_start':rows[start]['date'],
        'limitations':['Weekly indicators are not daily indicators. Close-only data cannot establish traded volume, candlestick patterns, ATR or future price targets. No buy/sell signal or probability forecast is asserted.']}
    if any(isinstance(v,float) and not math.isfinite(v) for v in result.values()):
        return {'available':False,'reason':'Non-finite technical calculation; no indicator was reported.'}
    return result
