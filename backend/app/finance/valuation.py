"""Explicit user-assumption FCFF valuation; never inferred company forecasts."""
from datetime import date
from math import isfinite
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

class ValuationInput(BaseModel):
    model_config = ConfigDict(extra='forbid', allow_inf_nan=False)
    company: str = Field(min_length=1, max_length=120)
    assumption_label: str = Field(min_length=1, max_length=160)
    valuation_date: date
    currency: Literal['INR', 'USD', 'EUR', 'GBP']
    unit: Literal['units', 'thousand', 'million', 'crore']
    base_revenue: float = Field(gt=0, le=1e15)
    revenue_growth_pct: float = Field(ge=-95, le=100)
    fcff_margin_pct: float = Field(ge=-100, le=100)
    discount_rate_pct: float = Field(gt=0, le=100)
    terminal_growth_pct: float = Field(ge=-20, le=20)
    cash: float = Field(ge=0, le=1e15)
    debt: float = Field(ge=0, le=1e15)
    shares_outstanding: float | None = Field(default=None, gt=0, le=1e16)
    years: int = Field(ge=1, le=10)
    sensitivity_discount_rates_pct: list[float] = Field(default_factory=list, max_length=7)
    sensitivity_terminal_growth_rates_pct: list[float] = Field(default_factory=list, max_length=7)

    @model_validator(mode='before')
    @classmethod
    def reject_booleans(cls, values):
        if isinstance(values, dict) and any(isinstance(v, bool) or
                (isinstance(v, list) and any(isinstance(x, bool) for x in v)) for v in values.values()):
            raise ValueError('Financial inputs must be numbers, not boolean values.')
        return values

    @model_validator(mode='after')
    def valid_terminal_value(self):
        rates = self.sensitivity_discount_rates_pct or [self.discount_rate_pct]
        growth = self.sensitivity_terminal_growth_rates_pct or [self.terminal_growth_pct]
        if self.discount_rate_pct <= self.terminal_growth_pct:
            raise ValueError('Discount rate must exceed terminal growth.')
        if any(not isfinite(r) or not 0 < r <= 100 for r in rates):
            raise ValueError('Sensitivity discount rates must be positive finite percentages up to 100.')
        if any(not isfinite(g) or not -20 <= g <= 20 for g in growth):
            raise ValueError('Sensitivity terminal growth must be finite and between -20% and 20%.')
        if any(r <= g for r in rates for g in growth):
            raise ValueError('Every sensitivity discount rate must exceed every terminal growth rate.')
        return self


class ValuationResult(BaseModel):
    model_config=ConfigDict(extra='allow',allow_inf_nan=False)
    available: bool
    company: str
    currency: str
    unit: str
    assumptions: dict
    enterprise_value: float
    equity_value: float
    terminal_value: float
    present_value_terminal: float
    value_per_share: float | None
    annual_projection: list[dict]
    sensitivity: list[dict]
    method: str
    limitations: list[str]


def discounted_cash_flow(payload: dict) -> dict:
    from app.finance.vendor.financetoolkit_intrinsic import get_intrinsic_value
    scenario = ValuationInput.model_validate(payload['scenario'])
    scale = {'units': 1, 'thousand': 1e3, 'million': 1e6, 'crore': 1e7}[scenario.unit]
    base_fcff = scenario.base_revenue * scenario.fcff_margin_pct / 100
    # The reviewed kernel expects shares in the same scale as the cash amounts.
    shares = scenario.shares_outstanding / scale if scenario.shares_outstanding else 1

    def value(discount, growth):
        result = get_intrinsic_value(base_fcff, scenario.revenue_growth_pct / 100,
            growth / 100, discount / 100, scenario.cash, scenario.debt, shares, scenario.years)
        numbers = {k: float(v) for k, v in result.iloc[:, 0].items()}
        if not all(isfinite(v) for v in numbers.values()):
            raise ValueError('Valuation exceeded finite numerical bounds.')
        return numbers

    calculated = value(scenario.discount_rate_pct, scenario.terminal_growth_pct)
    annual = []
    for year in range(1, scenario.years + 1):
        revenue = scenario.base_revenue * (1 + scenario.revenue_growth_pct / 100) ** year
        fcff = revenue * scenario.fcff_margin_pct / 100
        annual.append({'year': year, 'revenue': revenue, 'fcff': fcff,
            'present_value_fcff': fcff / (1 + scenario.discount_rate_pct / 100) ** year})
    sensitivity = [{'discount_rate_pct': r, 'terminal_growth_pct': g,
        'enterprise_value': x['Enterprise Value'], 'equity_value': x['Equity Value']}
        for r in (scenario.sensitivity_discount_rates_pct or [scenario.discount_rate_pct])
        for g in (scenario.sensitivity_terminal_growth_rates_pct or [scenario.terminal_growth_pct])
        for x in [value(r, g)]]
    result={'available': True, 'company': scenario.company, 'currency': scenario.currency,
        'unit': scenario.unit, 'as_of': scenario.valuation_date.isoformat(),
        'assumption_label': scenario.assumption_label, 'assumptions': scenario.model_dump(mode='json'),
        'input_classification': 'User-supplied scenario assumptions; not verified reported figures or forecasts.',
        'base_fcff': base_fcff, 'annual_projection': annual,
        'enterprise_value': calculated['Enterprise Value'], 'equity_value': calculated['Equity Value'],
        'terminal_value': calculated['Terminal Value'],
        'present_value_terminal': calculated['Terminal Value'] / (1 + scenario.discount_rate_pct / 100) ** scenario.years,
        'value_per_share': calculated['Intrinsic Value'] if scenario.shares_outstanding else None,
        'sensitivity': sensitivity,
        'method': 'FCFF = projected revenue * user FCFF margin; revenue grows at the user rate. End-year FCFF and terminal value are discounted at user WACC. EV = sum(discounted FCFF) + discounted terminal value; equity = EV + cash - debt.',
        'units': {'enterprise_value': f'{scenario.currency} {scenario.unit}',
            'equity_value': f'{scenario.currency} {scenario.unit}', 'value_per_share': scenario.currency},
        'limitations': ['Every financial input is an explicit user assumption; this scenario does not establish company fair value or investment suitability.',
            'FCFF margin is cash available to all capital providers; it is not EBIT margin or net profit margin. WACC must match FCFF.',
            'Constant annual growth/margin and end-year discounting; no automatic tax, capex, working-capital, dilution or mid-year assumptions.',
            'Negative equity/terminal values are retained rather than replaced; a stable-perpetuity model may be unsuitable for loss-making firms.',
            'Sensitivity cells vary only the user-entered discount/terminal rates and are scenarios, not probabilities.']}
    return ValuationResult.model_validate(result).model_dump(mode='json')
