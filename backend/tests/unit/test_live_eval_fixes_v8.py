"""Fix 8: second live evaluation of the failing cases (offline)."""
from app.chat import critic
from app.chat.router import decide_from_calls
from app.services import chat_agent
from app.services.chat_agent import AgentResult, PlanCall


def call(name, **args):
    return {'name': name, 'args': args}


def test_this_quarter_with_an_old_upload_also_searches_the_web():
    d = decide_from_calls('How is Reliance doing this quarter?', [call('search_documents', query='Reliance results')],
                          document_labels=['RIL Media Release Q2 FY2024-25'])
    assert d.route == 'research' and 'web_search' in [c.tool for c in d.plan.calls]
    d2 = decide_from_calls('How is Reliance doing this quarter?', [call('use_my_documents', question='Reliance')],
                           document_labels=['RIL Media Release Q2 FY2024-25'])
    assert d2.route == 'research' and 'web_search' in [c.tool for c in d2.plan.calls]
    d3 = decide_from_calls('What are the key risks in the report?', [call('search_documents', query='risks')],
                           document_labels=['Northwind FY2025'])
    assert d3.route == 'documents'


def test_ledger_row_citations_are_mapped_to_real_sources():
    r = AgentResult(sources=[{'citation_id': 'M1', 'title': 'HDFC', 'excerpt': '808.70'}, {'citation_id': 'M2', 'title': 'ICICI', 'excerpt': '1,585.00'}],
                    evidence=[{'metric': 'HDFC price', 'raw_value': 808.7, 'citation_id': 'M1'},
                              {'metric': 'ICICI price', 'raw_value': 1585.0, 'citation_id': 'M2'}])
    out = critic.remap_evidence_labels('HDFC 808.70 [E1] and ICICI 1,585.00 [E2]; both [E1, E2].', r)
    assert out == 'HDFC 808.70 [M1] and ICICI 1,585.00 [M2]; both [M1, M2].'
    assert chat_agent.check_labels(out, r)['verified']
    assert critic.remap_evidence_labels('See [E9] and [S1]', r) == 'See  and [S1]'


def test_percentage_point_gaps_on_fraction_ledgers_are_grounded():
    r = AgentResult(sources=[{'citation_id': 'S1', 'title': 'Northwind', 'excerpt': 'net margin'}],
                    evidence=[{'metric': 'Northwind net margin', 'raw_value': 0.0813}, {'metric': 'Infosys net margin', 'raw_value': 0.165}])
    assert critic.review('q', 'Northwind 8.13% vs Infosys 16.50%: Infosys is 8.37 percentage points higher [S1].', r)['ok']


def test_label_problems_alone_do_not_trigger_a_model_rewrite():
    from app.chat import graph
    state = {'revise': True, 'review': {'ok': False, 'ungrounded': [], 'audit_labels': ['REPORTED']}, 'started': 0.0,
             'result': AgentResult(review={'ok': False})}
    assert graph._after_critic(state) == 'done' and 'revise_skipped' not in state['result'].review


def test_lowercase_and_combined_tags_are_removed():
    from app.services.orchestrator_service import _plain_labels
    text = 'Revenue growth is -3.12% for 1H FY2025 (Derived). Margin 8.1% (Reported/Derived), price 363 (reported). Demand is soft - INFERENCE.'
    assert _plain_labels(text) == 'Revenue growth is -3.12% for 1H FY2025. Margin 8.1%, price 363. Demand is soft.'
    assert _plain_labels('Sales were reported higher; a derived metric') == 'Sales were reported higher; a derived metric'
