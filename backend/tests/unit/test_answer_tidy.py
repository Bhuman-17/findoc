"""After unsupported sentences are removed, no empty list skeletons or orphan headings remain."""
from app.chat.faithfulness import tidy


def test_empty_items_and_orphan_template_headings_are_removed():
    text = '- ARPU: Rs 195.1 [S1].\n\n2–4 supporting insights\n1. \n2. \n3.\n\nKey facts\n- EBITDA rose 17.8% [S1].'
    assert tidy(text) == '- ARPU: Rs 195.1 [S1].\n\nKey facts\n- EBITDA rose 17.8% [S1].'


def test_tables_figures_and_plain_answers_are_kept():
    table = 'Revenue grew 12% [S1].\n\n| Metric | Value |\n|---|---|\n| Revenue | 5,349 |'
    assert tidy(table) == table
    assert tidy('Revenue: Rs 5,349 cr') == 'Revenue: Rs 5,349 cr'
    assert tidy('Hello, Analyst!') == 'Hello, Analyst!'
