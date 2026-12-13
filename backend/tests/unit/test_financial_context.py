from app.domain.financial.context import financial_context, resolve_followup

DOCS=[{'id':'A','company':'Northstar Motors'},{'id':'B','company':'Alpine Automotive'}]

def turn(query, ids):
    return {'role':'assistant','payload':{'audit':{'financial_context':financial_context(query,ids,DOCS)}}}


def test_change_company_and_comparison_preserve_structured_metric_and_period():
    history=[turn('Northstar revenue FY2025',['A'])]
    change=resolve_followup('How much did it change compared to the previous year?',history,DOCS)
    assert change['context']['metric_ids']==['revenue_growth']
    assert change['context']['years']==[2024,2025]
    history.append(turn(change['query'], ['A']))
    other=resolve_followup('What about Alpine?',history,DOCS)
    assert other['context']['document_ids']==['B'] and other['context']['metric_ids']==['revenue_growth']
    history.append(turn(other['query'], ['B']))
    comparison=resolve_followup('Which performed better in terms of growth?',history,DOCS)
    assert set(comparison['context']['document_ids'])=={'A','B'}
    assert comparison['context']['metric_ids']==['revenue_growth']
    assert 'cash' not in comparison['query'].lower() and 'TechVision' not in comparison['query']


def test_current_authorization_and_selected_only_limit_history():
    history=[turn('Northstar revenue growth FY2024 to FY2025',['A']),turn('Alpine revenue growth FY2024 to FY2025',['B'])]
    limited=resolve_followup('Which performed better in terms of growth?',history,DOCS,scope_mode='CURRENT',selected_ids=['B'])
    assert 'clarification' in limited
    revoked=resolve_followup('Which performed better in terms of growth?',history,[DOCS[1]])
    assert 'clarification' in revoked


def test_context_never_reads_arbitrary_assistant_prose_as_metric_evidence():
    history=[{'role':'assistant','content':'The default answer is cash flow of 9999.','payload':{}}]
    assert resolve_followup('How much did it change?',history,DOCS) is None


def test_margin_change_requires_explicit_measure_instead_of_percentage_guess():
    result=resolve_followup('How much did it change compared to the previous year?', [turn('Northstar gross margin FY2025',['A'])],DOCS)
    assert 'clarification' in result

def test_unknown_what_about_never_silently_reuses_previous_company():
    result=resolve_followup('What about Unknown Motors?', [turn('Northstar revenue FY2025',['A'])], DOCS)
    assert 'clarification' in result

def test_supported_metric_switch_retains_company_but_changes_operation():
    result=resolve_followup('What about gross margin?', [turn('Northstar revenue growth FY2024 to FY2025',['A'])], DOCS)
    assert result['context']['metric_ids']==['gross_margin']
    assert result['context']['operation']=='reported'


def test_causal_followup_preserves_explanation_intent_for_report_retrieval():
    result=resolve_followup('Explain why that metric changed.',[turn('Northstar revenue growth FY2024 to FY2025',['A'])],DOCS)
    assert result['query'].startswith('Explain the source-backed drivers')
    assert result['context']['metric_ids']==['revenue_growth']
    assert result['context']['years']==[2024,2025]
