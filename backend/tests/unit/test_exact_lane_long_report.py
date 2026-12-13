"""A long PDF report is not refused by the spreadsheet row limit; a partial spreadsheet total still is."""
from types import SimpleNamespace
from app.chat import exact_table_lane as lane


class DB:
    def __init__(self, row): self.row = row
    def execute(self, _): return SimpleNamespace(first=lambda: self.row)


def test_pdf_report_is_not_treated_as_a_partial_spreadsheet():
    assert lane._is_spreadsheet(DB(('RIL-Media-Release.pdf', 'pdf')), 'd', 'o') is False


def test_spreadsheet_and_unknown_documents_keep_the_refusal():
    assert lane._is_spreadsheet(DB(('ledger.xlsx', 'xlsx')), 'd', 'o') is True
    assert lane._is_spreadsheet(DB(('data.csv', None)), 'd', 'o') is True
    assert lane._is_spreadsheet(DB(None), 'd', 'o') is True


def test_explicit_row_computation_is_recognised():
    assert lane._COMPUTE.search('Sum Revenue') and lane._COMPUTE.search('rank the segments by growth')
    assert not lane._COMPUTE.search("What is Jio's total subscriber base?")
    assert not lane._COMPUTE.search('How many new retail stores opened and what is the total store count?')
