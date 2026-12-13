from copy import deepcopy
import json
from app.investment.model_context import project_model_context


def test_projection_deduplicates_sources_without_changing_values_or_stored_ledger():
    source={'documentId':'owned-A','page':8,'url':'https://example.com/filing.pdf','sha256':'fixture-hash','as_of':'2026-03-31','row':'An original long source row '*100}
    rows=[{'entity':issuer,'value':value,'metricId':'Net Income','period':'FY2026','scope':'consolidated','unit':'INR crore','definition':'including NCI','evidence':[source,source]} for issuer,value in [('A',12),('B',7)]]
    data={'observations':{'records':rows,'companies':[{'symbol':'A','records':rows,'limitations':['Missing cash flow is not an adverse finding.']}]}}
    before=deepcopy(data)
    out=project_model_context(data)
    assert data==before
    assert len(out['source_reference_catalog'])==1
    for actual,original in zip(out['observations']['records'],rows):
        assert {k:v for k,v in actual.items() if k!='evidence'}=={k:v for k,v in original.items() if k!='evidence'}
        reference=out['source_reference_catalog'][actual['evidence'][0]['source_reference_id']]
        assert reference['page']==8 and reference['documentId']=='owned-A'
    assert 'records' not in out['observations']['companies'][0]
    assert len(json.dumps(out))<len(json.dumps(data))/2


def test_unknown_source_shapes_and_source_conflicts_remain_visible():
    data={'evidence':[{'unfamiliar':'retained'},{'documentId':'A','page':1},{'documentId':'B','page':1}], 'conflicts':['Scope mismatch']}
    out=project_model_context(data)
    assert out['evidence'][0]=={'unfamiliar':'retained'}
    assert len(out['source_reference_catalog'])==2 and out['conflicts']==data['conflicts']
