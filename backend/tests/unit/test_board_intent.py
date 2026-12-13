"""P3.2: which questions go to the Investment Board (golden-50 B01-B04, P02, P03, E01). Offline."""
import pytest

from app.chat.board_intent import classify, firm_decision


@pytest.mark.parametrize("q", [
    "₹15 lakh for 7 years, balanced: Infosys, HCL Tech, Wipro",
    "₹8 lakh for 5 years, careful: ITC, Hindustan Unilever, Nestle India",
    "₹12 lakh for 4 years, bold: Maruti Suzuki, Mahindra & Mahindra, Bajaj Auto",
    "Should I put ₹10 lakh in pharma or banks for 5 years?",
    "I've uploaded this report, I want to invest ₹5 lakh, what should I do?",
    "How should I split ₹20 lakh between large caps and mid caps for 10 years?",
])
def test_lump_sum_decisions_go_to_the_board(q):
    assert classify(q) == "board"


@pytest.mark.parametrize("q", [
    "My target is 60% equity / 40% debt but I'm now at 68/32. Do I need to rebalance and how?",
    "I am 30 with ₹50,000 monthly surplus and a moderate risk appetite. How should I split it?",
    "₹10,000 a month SIP for 10 years in Parag Parikh Flexi Cap or a Nifty 50 index fund?",
    "Should we increase allocation to emerging markets despite rising volatility?",
])
def test_savings_plans_rebalancing_and_firm_decisions_stay_out_of_the_board(q):
    assert classify(q) == "not_board"


def test_firm_decisions_are_governance():
    assert firm_decision("Should we increase allocation to emerging markets despite rising volatility?")
    assert not firm_decision("Should I put ₹10 lakh in pharma or banks for 5 years?")


@pytest.mark.parametrize("q", ["What is Infosys trading at?", "Explain capital gains tax", "Hii"])
def test_ordinary_questions_are_left_to_the_planner(q):
    assert classify(q) == "unsure"


@pytest.mark.parametrize("q", ["PPF maturity if I invest 1.5 lakh a year for 15 years at 7.1%",
                               "If I invest ₹5 lakh at 12% for 10 years what will it grow to?",
                               "EMI on a ₹20 lakh loan at 9% for 20 years"])
def test_calculations_are_not_board_decisions(q):
    assert classify(q) == "not_board"
