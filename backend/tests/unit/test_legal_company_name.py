"""Uploaded documents take the issuer's legal name from their own text, not the filename."""
from app.services.ingestion_service import infer_metadata, legal_company_name

RELEASE = ("Media Release\nCommenting on the results, Mukesh Ambani, Chairman, Reliance Industries Limited said ...\n"
           "CONSOLIDATED RELIANCE RETAIL VENTURES LIMITED (RRVL)\nIsha Ambani, Reliance Retail Ventures Limited, said\n"
           "Name of the Company: Reliance Industries Limited\n")


def test_filename_initials_break_a_tie_between_group_companies():
    assert legal_company_name('RIL-Media-Release-Q2.pdf', RELEASE) == 'Reliance Industries Limited'


def test_ltd_and_limited_are_one_name_and_caps_are_normalised():
    text = 'TATA CONSUMER PRODUCTS LIMITED\nTata Consumer Products Ltd. today announced\nAbout Tata Consumer Products Limited'
    assert legal_company_name('Q2FY26_press release.pdf', text) == 'Tata Consumer Products Limited'


def test_a_single_passing_mention_is_not_the_issuer():
    assert legal_company_name('notes.pdf', 'We met Acme Widgets Ltd once.') is None
    assert infer_metadata('my notes.pdf', 'We met Acme Widgets Ltd once.')['company_name'] == 'my notes'


def test_techvision_and_filename_fallback_unchanged():
    assert infer_metadata('x.pdf', 'TechVision annual report 2024')['company_name'] == 'TechVision Corporation'
    assert infer_metadata('Northstar_Synthetic_Financial_Report_2025.pdf', 'Northstar Motors report')['company_name'] == 'Northstar Synthetic Financial Report 2025'
