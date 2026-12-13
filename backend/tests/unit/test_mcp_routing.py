from app.services.mcp_service import financial_mcp
from app.services.router_service import query_router


def test_currency_pair_codes():
    assert financial_mcp._pair("current USD/INR exchange rate") == ("USD", "INR")


def test_currency_pair_aliases():
    assert financial_mcp._pair("exchange rate from INR to euro") == ("INR", "EUR")


def test_sgd_to_inr_code_pair():
    assert financial_mcp._pair("Give me 1 SGD is how many rupees") == ("SGD", "INR")


def test_singapore_dollar_typo_to_rupees():
    assert financial_mcp._pair("i singapore dollare to indian rupees") == ("SGD", "INR")


def test_fx_amount_extraction():
    assert financial_mcp._amount("convert 250 SGD to INR") == 250.0


def test_sgd_question_routes_to_mcp_without_exchange_rate_phrase():
    assert query_router.route("Give me 1 SGD is how many rupees").route == "MCP"


def test_currency_pair_generic_defaults_to_india_demo_pair():
    assert financial_mcp._pair("what is the exchange rate") == ("USD", "INR")
