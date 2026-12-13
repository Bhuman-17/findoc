"""Source-dimension-preserving ratios and earnings-quality observations.

Selected ratio kernels are vendored FinanceToolkit MIT code. Earnings-quality
methodology adapts JoelLewis financial-statements at pinned 5c498eacf7057e31238c4c5a8012a1afe9ec7c8a.
Missing disclosures are unavailable observations, never adverse findings.
"""
from collections import defaultdict
from decimal import Decimal
import math
import re
from pydantic import BaseModel,ConfigDict

from app.finance.vendor import financetoolkit_ratios as ratios

ALIASES = {
    'Total Revenue': 'revenue', 'Revenue from Operations': 'revenue',
    'Net Income': 'profit', 'Net Profit including non-controlling interests': 'profit',
    'Operating Cash Flow': 'cfo', 'Operating Income': 'ebit', 'EBIT': 'ebit',
    'Gross Profit': 'gross_profit', 'Cost of Goods Sold': 'cogs',
    'Total Assets': 'assets', 'Total Equity': 'equity', 'Total Debt': 'debt',
    'Current Assets': 'current_assets', 'Current Liabilities': 'current_liabilities',
    'Trade Receivables': 'receivables', 'Accounts Receivable': 'receivables',
    'Capital Expenditure': 'capex',
}


class DerivedFinancialMetric(BaseModel):
    model_config=ConfigDict(extra='allow',allow_inf_nan=False)
    entity: str
    scope: str
    period: str
    metric: str
    value: float
    unit: str
    formula: str
    inputs: list[dict]
    evidence: list[dict]


class StatementAnalysisResult(BaseModel):
    model_config=ConfigDict(extra='forbid',allow_inf_nan=False)
    available: bool
    metrics: list[DerivedFinancialMetric]
    missing_observations: list[str]
    method: str
    limitations: list[str]


def statement_analysis(payload: dict) -> dict:
    groups = defaultdict(dict)
    ambiguous = set()
    limitations, output, missing = [], [], []
    for record in payload.get('records', []):
        name = ALIASES.get(record.get('metricId'))
        # The existing extractor uses the explicit "company-level" sentinel
        # for whole-company cells. Named business segments remain excluded.
        whole_company = str(record.get('segment') or '').strip().casefold() in ('','company-level')
        if not name or not whole_company or record.get('scope') == 'segment':
            continue
        if not all(record.get(k) for k in ('entity', 'period', 'scope', 'unit', 'evidence')):
            limitations.append('A financial cell lacks required semantic dimensions/provenance; it was excluded.')
            continue
        if any(not (e.get('documentId') and isinstance(e.get('page'),int) and not isinstance(e.get('page'),bool) and e['page']>0
                or str(e.get('url','')).startswith('https://') and e.get('as_of')) for e in record['evidence']):
            limitations.append('A financial cell lacks an original dated URL or document/page reference; it was excluded.')
            continue
        value = record.get('value')
        if isinstance(value, bool) or not isinstance(value, (float, int)) or not math.isfinite(value):
            raise ValueError('Financial cells require finite numeric values.')
        key = (record['entity'], record['scope'], record['period'], record['unit'], record.get('scale', 'base'))
        if (key,name) in ambiguous:
            continue
        old = groups[key].get(name)
        if old and old.get('definition',old['metricId']) != record.get('definition',record['metricId']):
            # EBIT and operating income, for example, need not be equivalent.
            # Exclude this ambiguous input only; unrelated compatible cells still
            # support their own ratios. Never select whichever alias arrived last.
            ambiguous.add((key,name))
            groups[key].pop(name)
            limitations.append(f'{record["entity"]} {record["period"]} {record["scope"]}: incompatible {name} definitions excluded; review the original source cells.')
            continue
        if old and old['value'] != value:
            raise ValueError('Conflicting values for '+name+' in one company/period/scope/unit/definition.')
        groups[key][name] = record

    def emit(key, metric, value, formula, inputs, unit='%', note=''):
        if not math.isfinite(float(value)):
            raise ValueError('Derived financial value is non-finite.')
        entity, scope, period, currency_unit, scale = key
        output.append({'entity': entity, 'scope': scope, 'period': period, 'metric': metric,
            'value': float(value), 'unit': unit, 'source_unit': currency_unit, 'scale': scale,
            'status': 'derived', 'formula': formula, 'inputs': inputs,
            'evidence': [e for row in inputs for e in row['evidence']], 'interpretation': note})

    for key, rows in groups.items():
        entity, scope, period, unit, scale = key
        specifications = [
            ('EBIT margin', 'ebit', 'revenue', ratios.get_operating_margin, 100, 'EBIT / revenue * 100'),
            ('Net profit margin', 'profit', 'revenue', ratios.get_net_profit_margin, 100, 'net income / revenue * 100'),
            ('Cash conversion (CFO / net income)', 'cfo', 'profit', ratios.get_income_quality_ratio, 1, 'CFO / net income'),
            ('Current ratio', 'current_assets', 'current_liabilities', lambda a,b:a/b, 1, 'current assets / current liabilities'),
            ('Debt / equity', 'debt', 'equity', lambda a,b:a/b, 1, 'total debt / total equity'),
        ]
        for label, numerator, denominator, calculate, multiplier, formula in specifications:
            if numerator not in rows or denominator not in rows or rows[denominator]['value'] <= 0:
                missing.append(f'{entity} {period} {scope}: {label} needs compatible inputs and a positive denominator.')
                continue
            a,b = rows[numerator],rows[denominator]
            emit(key,label,calculate(a['value'],b['value'])*multiplier,formula,[a,b], '%' if multiplier==100 else 'ratio',
                'Observed cash conversion is not a verdict on recurring earnings; timing and accounting notes need review.' if numerator=='cfo' else '')
        if 'gross_profit' in rows and 'revenue' in rows and rows['revenue']['value'] > 0:
            a,b=rows['gross_profit'],rows['revenue']
            emit(key,'Gross margin',a['value']/b['value']*100,'gross profit / revenue * 100',[a,b])
        elif 'cogs' in rows and 'revenue' in rows and rows['revenue']['value']>0 and rows['cogs']['value']>=0:
            a,b=rows['revenue'],rows['cogs']
            emit(key,'Gross margin',ratios.get_gross_margin(a['value'],b['value'])*100,'(revenue - positive cost of goods sold) / revenue * 100',[a,b])
        if 'current_assets' in rows and 'current_liabilities' in rows:
            a,b=rows['current_assets'],rows['current_liabilities']
            emit(key,'Net current assets',Decimal(str(a['value']))-Decimal(str(b['value'])),
                'current assets - current liabilities',[a,b],unit,
                'Accounting working capital; not operating NWC excluding cash and financing liabilities.')
        if 'cfo' in rows and 'capex' in rows and rows['capex'].get('cash_flow_sign') in ('outflow_magnitude','signed_outflow'):
            a,b=rows['cfo'],rows['capex'];signed=b['cash_flow_sign']=='signed_outflow'
            if (signed and b['value']>0) or (not signed and b['value']<0):
                raise ValueError('Capital expenditure sign conflicts with its declared convention.')
            emit(key,'CFO less capital expenditure',a['value']+(b['value'] if signed else -b['value']),
                'CFO + signed capital outflow' if signed else 'CFO - capital outflow magnitude',[a,b],unit,
                'Not labelled FCFF or FCFE: interest and borrowing classifications have not been established.')
        if not re.fullmatch(r'FY20\d{2}', period):
            continue  # Never annualize quarter/half-year cells or mix duration definitions.
        previous_key=(entity,scope,'FY'+str(int(period[2:])-1),unit,scale)
        previous=groups.get(previous_key,{})
        for name,label in [('revenue','Revenue growth'),('profit','Net income growth'),('cfo','CFO growth'),('receivables','Receivables growth')]:
            if name in rows and name in previous and previous[name]['value']!=0 and rows[name].get('definition',rows[name]['metricId'])==previous[name].get('definition',previous[name]['metricId']):
                a,b=previous[name],rows[name]
                change=(Decimal(str(b['value']))-Decimal(str(a['value'])))/abs(Decimal(str(a['value'])))*100
                emit(key,label,change,'(current - previous) / abs(previous) * 100',[a,b])
        for balance,label,calculate in [('assets','Return on average assets',ratios.get_return_on_assets),('equity','Return on average equity',ratios.get_return_on_equity)]:
            if 'profit' in rows and balance in rows and balance in previous:
                a,b=previous[balance],rows[balance]
                average=(a['value']+b['value'])/2
                if average>0 and a.get('definition',a['metricId'])==b.get('definition',b['metricId']):
                    emit(key,label,calculate(rows['profit']['value'],average)*100,'net income / average opening and closing '+balance+' * 100',[rows['profit'],a,b])
                    if balance=='assets' and 'cfo' in rows:
                        emit(key,'Accruals / average assets',(rows['profit']['value']-rows['cfo']['value'])/average*100,
                            '(net income - CFO) / average total assets * 100',[rows['profit'],rows['cfo'],a,b],
                            note='Describes accrual/cash divergence; does not prove manipulation or predict restatement.')
    result={'available': bool(output), 'metrics': output, 'missing_observations': list(dict.fromkeys(missing)),
        'method': 'Exact entity/period/scope/currency-unit/scale buckets; compatible source definitions; positive ratio denominators; annual growth only over consecutive FY periods.',
        'limitations': list(dict.fromkeys(limitations))+['Missing disclosures are unavailable observations, not negative financial signals.',
            'Ratios do not establish valuation, earnings sustainability, accounting fraud or investment suitability.',
            'Cash-flow classification, profit attribution, seasonality and one-off items require source-note review. No statutory tax rates or forecast assumptions are inserted.']}
    return StatementAnalysisResult.model_validate(result).model_dump(mode='json')


def earnings_quality(payload: dict) -> dict:
    report = statement_analysis(payload)
    selected = ('Cash conversion','Accruals','Revenue growth','Receivables growth','CFO growth','Net income growth','Net current assets')
    report['metrics'] = [m for m in report['metrics'] if m['metric'].startswith(selected)]
    report['available'] = bool(report['metrics'])
    return report
