"""Historical constant-weight portfolio risk on validated aligned weekly returns."""
from datetime import date
import math

import numpy as np
from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.finance.market_analysis import return_matrix


class PortfolioAssumptions(BaseModel):
    model_config = ConfigDict(extra='forbid', allow_inf_nan=False)
    weights: dict[str, float] = Field(min_length=1, max_length=6)
    annual_risk_free_rate_pct: float | None = Field(default=None, ge=-20, le=100)

    @model_validator(mode='before')
    @classmethod
    def numeric_weights(cls, values):
        if isinstance(values, dict):
            if any(isinstance(v, bool) for v in (values.get('weights') or {}).values()) or isinstance(values.get('annual_risk_free_rate_pct'), bool):
                raise ValueError('Weights and risk-free rate must be numeric, not boolean.')
        return values

    @model_validator(mode='after')
    def fully_invested(self):
        if any(not math.isfinite(w) or not 0 <= w <= 100 for w in self.weights.values()):
            raise ValueError('Long-only weights must be finite percentages between zero and 100.')
        if not math.isclose(sum(self.weights.values()), 100, abs_tol=1e-7):
            raise ValueError('Explicit weights, including any CASH, must total 100%.')
        return self


class PortfolioRiskResult(BaseModel):
    model_config=ConfigDict(extra='allow',allow_inf_nan=False)
    available: bool
    symbols: list[str]
    currency: str
    assumptions: PortfolioAssumptions
    observations: int = Field(ge=104)
    historical_var_95_pct: float
    expected_shortfall_95_pct: float
    annualised_volatility_pct: float = Field(ge=0)
    maximum_drawdown_pct: float | None
    sharpe_ratio: float | None
    annualised_covariance: list[list[float]]
    method: str
    limitations: list[str]


def historical_portfolio_risk(payload: dict) -> dict:
    assumptions = PortfolioAssumptions.model_validate(payload['assumptions'])
    snapshot = payload['snapshot']
    histories = snapshot.get('histories', [])
    symbols = [h.get('symbol') for h in histories]
    if not histories or len(set(symbols)) != len(symbols):
        raise ValueError('Each selected issuer must have exactly one history.')
    if set(assumptions.weights) - {'CASH'} != set(symbols):
        raise ValueError('History issuers must exactly match explicitly weighted issuers; no substitution.')
    if len({h.get('currency') for h in histories}) != 1 or not histories[0].get('currency'):
        raise ValueError('Portfolio histories need one verified currency; no implicit FX conversion.')
    for history in histories:
        if not all(history.get(k) for k in ('available', 'source', 'url', 'currency')):
            raise ValueError('Verified original source and currency required for every holding.')
        rows = history.get('series', [])
        dates = [date.fromisoformat(r['date']) for r in rows]
        if not rows or history.get('as_of') != rows[-1]['date'] or any(b <= a or (b-a).days < 3 for a, b in zip(dates, dates[1:])):
            raise ValueError('Ordered weekly observations matching source as-of dates required.')
        if any(isinstance(r['adjusted_close'], bool) for r in rows):
            raise ValueError('Boolean prices are invalid.')
    symbols, returns, dates = return_matrix(snapshot)
    weights = np.array([assumptions.weights[s] / 100 for s in symbols])
    portfolio = returns @ weights
    covariance = np.atleast_2d(np.cov(returns, rowvar=False, ddof=1)) * 52
    variance = float(weights @ covariance @ weights)
    volatility = math.sqrt(max(0, variance))
    threshold = float(np.quantile(portfolio, .05, method='linear'))
    tail = portfolio[portfolio <= threshold]
    mean = float(portfolio.mean())
    # Drawdown uses the last contiguous common-date segment, not a chain with
    # missing weeks silently removed. Risk estimates use all valid intervals.
    gaps = [(date.fromisoformat(b)-date.fromisoformat(a)).days > 10 for a, b in zip(dates, dates[1:])]
    start = max((i+1 for i, gap in enumerate(gaps) if gap), default=0)
    prices = {h['symbol']: {r['date']: float(r['adjusted_close']) for r in h['series']} for h in histories}
    segment = dates[start:]
    segment_returns = np.array([[prices[s][b]/prices[s][a]-1 for s in symbols] for a,b in zip(segment, segment[1:])])
    drawdown = None
    if len(segment_returns):
        wealth = np.r_[1.0, np.cumprod(1 + segment_returns @ weights)]
        drawdown = float(np.min(wealth / np.maximum.accumulate(wealth) - 1) * 100)
    invested = float(weights.sum())
    normalized = weights / invested if invested > 0 else weights
    hhi = float(normalized @ normalized)
    asset_vol = np.sqrt(np.maximum(np.diag(covariance), 0))
    weighted_standalone_vol = float(weights @ asset_vol)
    risk_free = assumptions.annual_risk_free_rate_pct
    weekly_rf = (1 + risk_free/100) ** (1/52) - 1 if risk_free is not None else None
    sharpe = ((mean-weekly_rf)*52/volatility) if weekly_rf is not None and volatility > 0 else None
    result={'available': True, 'symbols': symbols, 'currency': histories[0]['currency'],
        'assumptions': assumptions.model_dump(), 'observations': len(portfolio), 'tail_observations': len(tail),
        'history_start': dates[0], 'as_of': dates[-1], 'frequency': 'weekly',
        'excluded_gap_intervals': len(dates)-1-len(portfolio),
        'historical_var_95_pct': threshold*100, 'expected_shortfall_95_pct': float(np.mean(tail))*100,
        'worst_week_return_pct': float(portfolio.min()*100), 'annualised_volatility_pct': volatility*100,
        'annualised_arithmetic_mean_return_pct': mean*52*100,
        'maximum_drawdown_pct': drawdown if not any(gaps) else None,
        'last_contiguous_drawdown_pct': drawdown, 'drawdown_observations':len(segment_returns),
        'drawdown_start': segment[0], 'drawdown_end': segment[-1],
        'issuer_hhi': hhi if invested > 0 else None, 'effective_issuer_count': 1/hhi if hhi > 0 else None,
        'invested_weight_pct': invested*100,
        'cash_weight_pct': assumptions.weights.get('CASH', 0),
        'diversification_ratio': weighted_standalone_vol/volatility if volatility > 0 else None,
        'sharpe_ratio': sharpe, 'annualised_covariance': covariance.tolist(),
        'method': 'Aligned weekly simple adjusted returns; explicit long-only constant target weights imply weekly rebalancing. Sample covariance (ddof=1) annualised by 52. 95% historical VaR is the linear fifth percentile; expected shortfall averages returns at/below it. Cash earns zero.',
        'units': {k: '% signed weekly return' for k in ('historical_var_95_pct','expected_shortfall_95_pct','worst_week_return_pct')},
        'limitations': ['Historical statistics are not forecasts or guaranteed loss limits; weights, dates, adjustment quality and lookback matter.',
            'No transaction costs, taxes, slippage or FX conversion. Cash has zero return; issuer HHI normalizes non-cash weights to 100% and is unavailable for all-cash portfolios.',
            'Missing-week intervals are excluded without filling. Full-window drawdown is unavailable if common weeks are missing; the separate last-contiguous-segment drawdown has its own dates and observation count.',
            'Sharpe is unavailable without an explicit annual effective risk-free rate or with zero sample volatility. The rate is converted geometrically to weekly before computing arithmetic excess-return Sharpe.',
            'Diversification ratio compares weighted standalone volatility to portfolio volatility; it is undefined with zero portfolio volatility.']}
    return PortfolioRiskResult.model_validate(result).model_dump(mode='json')
