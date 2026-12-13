"""MASTER RUN 3 final check: company names come from the curated list AND the NSE catalog, and a name inside a
longer company name ("Mahindra" in "Kotak Mahindra Bank") never selects another company."""
import pytest

from app.services.chat_agent import _SYMBOL_OF, named_companies


@pytest.mark.parametrize("question,expected", [
    ("Compare Kotak Mahindra Bank and Axis Bank share prices", ["Kotak Mahindra Bank", "Axis Bank"]),
    ("Kotak Mahindra Bank vs Mahindra and Mahindra", ["Kotak Mahindra Bank", "Mahindra and Mahindra"]),
    ("What is Mahindra trading at?", ["Mahindra and Mahindra"]),
    ("Compare HDFC Bank and ICICI Bank share prices", ["HDFC Bank", "ICICI Bank"]),
    ("Compare TCS and Infosys", ["Tata Consultancy Services", "Infosys"]),
    ("What is the RBI repo rate?", []),
])
def test_named_companies(question, expected):
    assert named_companies(question) == expected


def test_catalog_names_carry_their_symbol():
    named_companies("Axis Bank share price")
    assert _SYMBOL_OF["Axis Bank"] == "AXISBANK"
