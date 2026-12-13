"""Progressively loaded schema descriptions; never an executable plugin discovery path."""
from pydantic import BaseModel,ConfigDict,Field


class FinancialEvidenceCell(BaseModel):
    model_config=ConfigDict(extra='allow',allow_inf_nan=False)
    entity: str
    metricId: str
    value: float
    period: str
    scope: str
    unit: str
    evidence: list[dict] = Field(min_length=1)


class FinancialEvidenceInput(BaseModel):
    model_config=ConfigDict(extra='allow')
    records: list[FinancialEvidenceCell]


def describe(skill_id):
    from .registry import DEFINITIONS
    from .schemas import SkillResult
    definition=DEFINITIONS.get(skill_id)
    if definition is None:raise ValueError('Unknown reviewed skill')
    if skill_id=='assumption-dcf':
        from app.finance.valuation import ValuationInput,ValuationResult
        input_schema=ValuationInput.model_json_schema();output=ValuationResult.model_json_schema()
    elif skill_id=='portfolio-tail-risk':
        from app.finance.portfolio_risk import PortfolioAssumptions,PortfolioRiskResult
        input_schema={'type':'object','required':['snapshot','assumptions'],'properties':{
            'snapshot':{'type':'object','description':'Server-owned canonical adjusted weekly histories; callers cannot upload raw market observations to the public API.'},
            'assumptions':PortfolioAssumptions.model_json_schema()}}
        output=PortfolioRiskResult.model_json_schema()
    elif skill_id in ('statement-ratios','earnings-quality'):
        from app.finance.statement_analysis import StatementAnalysisResult
        input_schema=FinancialEvidenceInput.model_json_schema();output=StatementAnalysisResult.model_json_schema()
    else:
        input_schema={'type':'object','required':['symbol','currency','source','url','as_of','series'],'properties':{
            'symbol':{'type':'string'},'currency':{'type':'string'},'source':{'type':'string'},'url':{'type':'string'},'as_of':{'type':'string','format':'date'},
            'series':{'type':'array','items':{'type':'object','required':['date','adjusted_close'],'properties':{
                'date':{'type':'string','format':'date'},'adjusted_close':{'type':'number','exclusiveMinimum':0}}}}}}
        output=SkillResult.model_json_schema()
    return {'definition':definition.model_dump(mode='json'),'input_schema':input_schema,'output_schema':output,
        'envelope_schema':SkillResult.model_json_schema(),
        'trust':'Fixed reviewed local adapter; schema metadata does not grant tool permissions or authorize arbitrary financial observations.'}
