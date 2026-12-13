"""One approved invocation interface for existing governed financial calculations."""
import hashlib
import json
import logging
import time
import uuid
from app.core.settings import settings
from .schemas import SkillDefinition, SkillResult
from .policy import authorize
from .loader import load

logger = logging.getLogger(__name__)
WEEKLY = SkillDefinition(
    id='weekly-technicals', name='Weekly technical analysis', version='1.0.0',
    description='SMA, Wilder RSI, MACD and observed drawdown from consecutive weekly adjusted closes.',
    license='MIT (methodology); existing FinDoc implementation',
    origin='TraderMonty methodology adaptation', upstream_ref='52c932329e25a614eea9e55f7aa8e7677e8c0b84',
    provenance='https://github.com/tradermonty/claude-trading-skills/tree/main/skills/technical-analyst',
    intents=('weekly technical analysis', 'historical drawdown', 'moving averages'),
    workspaces=('assistant', 'dashboard', 'research', 'compare', 'portfolio', 'investment_board'),
    roles=('research', 'market', 'risk'), tool_ids=('market_history',),
    required_evidence=('verified issuer identity', 'at least 50 consecutive weekly positive adjusted closes',
                       'original history source and dates', 'explicit currency'),
)
TAIL_RISK = SkillDefinition(
    id='historical-tail-risk', name='Historical weekly tail risk', version='1.0.0',
    description='Historical 95% VaR and expected shortfall from verified weekly adjusted returns; signed percentages, not forecasts.',
    license='MIT methodology; independent FinDoc implementation',
    origin='FinanceToolkit methodology adaptation', upstream_ref='fd2e313e8c287ac907900ff20af586330ccd9564',
    provenance='https://github.com/JerBouma/FinanceToolkit/tree/fd2e313e8c287ac907900ff20af586330ccd9564/financetoolkit/risk',
    intents=('historical tail risk','historical VaR','expected shortfall'),
    workspaces=WEEKLY.workspaces, roles=('research','market','risk'), tool_ids=('market_history',),
    required_evidence=('verified issuer/source/currency', 'at least 104 valid weekly adjusted returns',
                       'ordered dated prices; no filling missing weeks'),
)
STATEMENTS = SkillDefinition(id='statement-ratios', name='Evidence-backed statement ratios', version='1.0.0',
    description='Compatible statement margins, cash conversion, liquidity, leverage and average-balance returns.',
    license='MIT; selected vendored FinanceToolkit kernels', origin='FinanceToolkit',
    provenance='https://github.com/JerBouma/FinanceToolkit', upstream_ref='e21c8da77ad75e31751547ab0b57d52cb851507a',
    input_schema='financial-evidence-v1', output_schema='statement-analysis-v1',
    intents=('statement analysis','financial ratios','profitability'), workspaces=WEEKLY.workspaces+('document_viewer',),
    roles=('research','fundamental'), tool_ids=('company_fundamentals','report_metrics'),
    required_evidence=('owned or verified source cells','matching company/period/scope/unit/scale/definitions'))
EARNINGS = SkillDefinition(id='earnings-quality', name='Cash-backed earnings observations', version='1.0.0',
    description='CFO/net income, accruals and revenue/receivables trends without unsupported manipulation claims.',
    license='MIT methodology adaptation', origin='JoelLewis Finance Skills',
    provenance='https://github.com/JoelLewis/finance_skills', upstream_ref='5c498eacf7057e31238c4c5a8012a1afe9ec7c8a',
    input_schema='financial-evidence-v1', output_schema='statement-analysis-v1',
    intents=('earnings quality','cash conversion','accruals'), workspaces=STATEMENTS.workspaces,
    roles=STATEMENTS.roles, tool_ids=STATEMENTS.tool_ids, required_evidence=STATEMENTS.required_evidence)
DCF = SkillDefinition(id='assumption-dcf', name='Explicit-assumption FCFF valuation', version='1.0.0',
    description='User-labelled revenue/margin/growth/WACC FCFF scenario, equity bridge and sensitivity.',
    license='MIT; vendored FinanceToolkit intrinsic-value kernel', origin='FinanceToolkit',
    provenance='https://github.com/JerBouma/FinanceToolkit', upstream_ref=STATEMENTS.upstream_ref,
    input_schema='valuation-scenario-v1', output_schema='valuation-result-v1',
    intents=('DCF','valuation scenario'), workspaces=WEEKLY.workspaces+('valuation',),
    roles=('research','fundamental'), tool_ids=('valuation_scenario',),
    required_evidence=('explicit labelled assumptions','currency and scale','WACC greater than terminal growth'))
PORTFOLIO = SkillDefinition(id='portfolio-tail-risk', name='Aligned historical portfolio risk', version='1.0.0',
    description='Explicit-weight portfolio VaR, expected shortfall, volatility, drawdown and optional Sharpe.',
    license='FinDoc implementation; MIT FinanceToolkit historical-tail methodology', origin='FinDoc / FinanceToolkit methodology',
    provenance=TAIL_RISK.provenance, upstream_ref='fd2e313e8c287ac907900ff20af586330ccd9564',
    input_schema='portfolio-history-v1', output_schema='portfolio-risk-v1',
    intents=('portfolio risk','portfolio VaR','portfolio expected shortfall'), workspaces=WEEKLY.workspaces,
    roles=('research','risk','portfolio'), tool_ids=('market_risk',),
    required_evidence=('explicit weights totaling 100%','at least 104 aligned weekly returns','same currency and verified source identities'))
DEFINITIONS = {d.id: d for d in (WEEKLY, TAIL_RISK, STATEMENTS, EARNINGS, DCF, PORTFOLIO)}


def calculation_identity(definition, payload):
    """Formula/numeric identity excludes retrieval timestamps and source presentation."""
    def numeric_history(h):
        return {k:h.get(k) for k in ('symbol','exchange','provider_symbol','currency','series')}
    if definition.input_schema=='market-history-v1':
        inputs=numeric_history(payload)
    elif definition.input_schema=='portfolio-history-v1':
        inputs={'histories':[numeric_history(h) for h in payload['snapshot']['histories']], 'assumptions':payload['assumptions']}
    elif definition.input_schema=='financial-evidence-v1':
        fields=('symbol','entity','metricId','value','period','scope','unit','scale','definition','segment','cash_flow_sign')
        inputs=sorted([{k:r.get(k) for k in fields} for r in payload.get('records',[])],key=lambda r:json.dumps(r,sort_keys=True))
    else:
        inputs=payload.get('scenario',{})
    return hashlib.sha256(json.dumps({'skill':definition.id,'version':definition.version,'inputs':inputs},
        sort_keys=True,separators=(',',':'),allow_nan=False,default=str).encode()).hexdigest()


def catalog(*, role=None):
    return [d.model_dump(mode='json') | {'available': settings.financial_skills_enabled,'schema_url':f'/api/research/skills/{d.id}/schema'}
            for d in DEFINITIONS.values() if role is None or role in d.roles]


def invoke(skill_id, history, *, workspace, role, tool_id, trace_id=None):
    """Internal callers supply authorized provider observations, never prompt instructions.

    Public APIs do not accept raw histories or caller-supplied executable/tool/role IDs.
    Source identity and input digest travel with the exact unrounded calculation.
    """
    definition = DEFINITIONS.get(skill_id)
    if definition is None:
        raise ValueError('Unknown reviewed skill')
    authorize(definition, workspace=workspace, role=role, tool_id=tool_id)
    fingerprint = hashlib.sha256(json.dumps(history, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()).hexdigest()
    correlation = trace_id or uuid.uuid4().hex
    result = SkillResult(skill_id=skill_id, skill_version=definition.version, available=False,
        status='unavailable', symbol=history.get('symbol', ''), currency=history.get('currency'),
        as_of=history.get('as_of'), retrieved_at=history.get('fetched_at'),
        input_fingerprint=fingerprint, calculation_id=calculation_identity(definition, history), trace_id=correlation)
    started = time.perf_counter()
    if not settings.financial_skills_enabled:
        result.status = 'disabled'
        result.limitations = ['Optional financial skills are disabled; source history remains available.']
    elif definition.input_schema=='market-history-v1' and (not history.get('source') or not history.get('url') or not history.get('currency') or not history.get('symbol')):
        result.limitations = ['Verified source, issuer and currency are required for technical analysis.']
    else:
        # Observability is optional; calculations never depend on remote export.
        from app.investment.observability import observation
        with observation('financial.skill.'+skill_id, skill_id=skill_id,
                         skill_version=definition.version, agent=role, tool=tool_id, request_id=correlation) as trace:
            if trace is not None and not trace_id:
                correlation=trace.trace_id
                result.trace_id=correlation
            try:
                from app.services import cache_service as cache
                from app.db.scope import PRINCIPAL
                owner=PRINCIPAL.get()
                if owner and cache.enabled():
                    # Full input identity includes every evidence cell/source and
                    # assumption. Policy authorization above runs on every hit.
                    output=cache.get_or_compute('financial-calculation',
                        {'skill':skill_id,'version':definition.version,'input':fingerprint,
                         'workspace':workspace,'role':role,'tool':tool_id,
                         'implementation':cache.code_version(__file__,__import__('pathlib').Path(__file__).parents[1]/'finance')},
                        lambda:load(skill_id)(history),ttl=3600,owner=owner)
                else:
                    output = load(skill_id)(history)
            except (ValueError, TypeError, KeyError, ArithmeticError):
                output = {'available':False,'reason':f'{definition.name} could not validate these observations. Review source dimensions, conflicting definitions and required inputs; original evidence remains available.'}
        result.available = bool(output.get('available'))
        result.status = 'derived' if result.available else 'unavailable'
        result.output = output
        result.history_start = output.get('history_start')
        result.limitations = list(dict.fromkeys(history.get('limitations', []) + output.get('limitations', [])
                                               + ([output['reason']] if output.get('reason') else [])))
        result.evidence = history.get('evidence') or [{k: history.get(k) for k in ('symbol', 'entity', 'source', 'url', 'exchange', 'provider_symbol', 'as_of', 'fetched_at', 'currency')}]
        result.calculation = {'method': output.get('method'), 'observations': output.get('observations'),
                              'frequency': output.get('frequency','weekly' if definition.input_schema=='market-history-v1' else 'not_applicable'),
                              'input_fingerprint': fingerprint, 'calculation_id': result.calculation_id,
                              'units': output.get('units') or ({'sma_20_week': history.get('currency'), 'sma_50_week': history.get('currency'),
                                        'rsi_14_week': 'index 0..100', 'macd_12_26_week': history.get('currency'),
                                        'macd_signal_9_week': history.get('currency'), 'max_drawdown_pct': '%'} if definition.input_schema=='market-history-v1' else {})}
    logger.info('financial_skill', extra={'skill': {'id': skill_id, 'version': definition.version,
        'role': role, 'workspace': workspace, 'tool': tool_id, 'trace_id': correlation,
        'input_fingerprint': fingerprint, 'status': result.status,
        'elapsed_ms': round((time.perf_counter()-started)*1000, 2)}})
    return result.model_dump(mode='json')
