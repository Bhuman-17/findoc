"""Phase 1.2: fixes from the second 20-question live run (offline)."""
from types import SimpleNamespace as NS

from app.chat.router import decide_from_calls
from app.data import open_web
from app.services import chat_agent


def call(name, **args):
    return {'name': name, 'args': args}


def test_report_vs_public_company_adds_public_data(monkeypatch):
    monkeypatch.setattr(chat_agent, '_supported_symbols', lambda: ['INFY', 'TCS'])
    d = decide_from_calls("How do my report's margins compare with Infosys?", [call('search_documents', query='margins')],
                          document_labels=['Northwind FY2025'])
    tools = [c.tool for c in d.plan.calls]
    assert d.route == 'research' and 'documents' in tools and 'company_research' in tools
    assert next(c for c in d.plan.calls if c.tool == 'company_research').symbols == ['INFY']
    d2 = decide_from_calls("How do my report's margins compare with Infosys?", [call('use_my_documents', question='margins')],
                           document_labels=['Northwind FY2025'])
    assert d2.route == 'research' and 'company_research' in [c.tool for c in d2.plan.calls]


def test_unsupported_public_company_falls_back_to_web(monkeypatch):
    monkeypatch.setattr(chat_agent, '_supported_symbols', lambda: [])
    d = decide_from_calls('Compare my report with Infosys margins', [call('search_documents', query='margins')],
                          document_labels=['Northwind FY2025'])
    assert 'web_search' in [c.tool for c in d.plan.calls]


def test_documents_only_questions_stay_on_the_document_path():
    d = decide_from_calls('What are the key risks in the report?', [call('use_my_documents', question='risks')],
                          document_labels=['Northwind FY2025'])
    assert d.route == 'documents'


def test_focus_excerpt_keeps_the_answering_passage():
    filler = ' '.join(f'Paragraph {i} about the fund house history and awards.' for i in range(300))
    text = 'Parag Parikh Flexi Cap Fund overview. ' + filler + ' Expense ratio | 0.69%. Exit load 2%.'
    out = open_web.focus_excerpt(text, 'Parag Parikh Flexi Cap expense ratio factsheet')
    assert len(out) <= 3500 and 'Expense ratio | 0.69%' in out and out.startswith('Parag Parikh Flexi Cap Fund overview.')
    assert open_web.focus_excerpt('short text', 'q') == 'short text'


def test_table_rows_with_figures_are_kept():
    html = (b"<html><head><title>Factsheet</title></head><body><h1>PPFAS factsheet</h1><p>" + b"x" * 40 +
            b"</p><table><tr><td>Expense ratio</td><td>0.69%</td></tr><tr><td>Name</td><td>Fund</td></tr></table></body></html>")
    page = open_web.parse_html(html, 'https://example.com/f')
    assert 'Expense ratio | 0.69%' in page['excerpt'] and 'Name | Fund' not in page['excerpt']


def test_uppercase_audit_tags_become_plain_words():
    from app.services.orchestrator_service import _plain_labels
    text = 'Infosys margin: NOT DISCLOSED in the report. Revenue 120 (REPORTED); margin 8.1% (DERIVED). INFERENCE: demand is soft.'
    out = _plain_labels(text)
    assert 'NOT DISCLOSED' not in out and 'not disclosed in the report' in out and 'Revenue 120;' in out and 'margin 8.1%.' in out
    assert 'interpretation:' in out
    assert _plain_labels('NOTREPORTED codes and REPORTEDLY') == 'NOTREPORTED codes and REPORTEDLY'


def test_answer_prompt_no_longer_asks_for_uppercase_tags():
    from app.services.prompts import ANSWER_FALLBACK
    assert 'never as uppercase tags' in ANSWER_FALLBACK and 'label the result Derived' not in ANSWER_FALLBACK
