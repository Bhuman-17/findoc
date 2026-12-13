"""v1.2 fix 2: absence statements survive the unsupported-sentence filter; invented figures still do not."""
from app.chat import faithfulness as fa

SOURCES = [{"citation_id": "S1", "excerpt": "Meera Iyer, Managing Director & CEO of Aster Foods Limited, said FY2025 was our strongest year."}]


def test_number_free_absence_statement_is_kept():
    answer = ("The Aster report does not mention any cost cuts announced by Rahul Menon. "
              "Meera Iyer, Managing Director & CEO of Aster Foods Limited, said FY2025 was the strongest year. [S1]")
    assert fa.unsupported(answer, SOURCES) == []
    assert fa.states_absence("Market share is not disclosed in the supplied documents.")


def test_absence_wording_with_a_figure_is_still_checked():
    answer = "Rahul Menon did not report cost cuts, but the company cut costs by Rs 150 crore across all plants and regions."
    assert fa.unsupported(answer, SOURCES) == [answer]           # has a figure: not exempt, and unsupported
    assert not fa.states_absence("Costs were not disclosed but fell 12% to Rs 150 crore.")


def test_unrelated_unsupported_sentence_still_removed():
    assert fa.unsupported("Banyan expanded into three new export markets during the fourth quarter last year.", SOURCES)


def test_prompts_carry_the_absent_information_rule():
    from app.services.prompts import ANSWER_FALLBACK
    from app.services.chat_agent import COMPOSER_RULES
    for text in (ANSWER_FALLBACK, COMPOSER_RULES):
        assert "Absent information" in text and "FIRST sentence" in text and "do not estimate" in text
