"""MASTER RUN 4, 2.4: per-sentence faithfulness — numbers match the cited source, invented figures are left out,
only cited sources are returned, and excerpts show the supporting text. Offline, no model call."""
from __future__ import annotations

from types import SimpleNamespace

from app.chat import faithfulness as f

S1 = {"citation_id": "S1", "source_type": "DOCUMENT", "title": "Annual report p. 4", "page_number": 4,
      "excerpt": "Revenue from operations rose to 5,349 crore in Q1 FY27. EBITDA was 730 crore."}
S2 = {"citation_id": "S2", "source_type": "DOCUMENT", "title": "Annual report p. 9", "page_number": 9,
      "excerpt": "Net debt fell to 1,214 crore; the board proposed a dividend."}
S3 = {"citation_id": "S3", "source_type": "DOCUMENT", "title": "Annual report p. 12", "page_number": 12,
      "excerpt": "Employee headcount and offices."}


def _result():
    return SimpleNamespace(sources=[S1, S2, S3], evidence=[], notes=[], review={})


def test_each_sentence_number_is_checked_against_its_cited_source():
    rep = f.sentence_report("q", "Revenue was 5,349 crore [S1]. Net debt was 1,214 crore [S1].", _result())
    assert rep[0]["numbers"][0]["in_cited"] is True
    second = rep[1]["numbers"][0]
    assert second["in_cited"] is False and second["other_sources"] == ["S2"] and second["grounded"] is True


def test_attribution_adds_the_source_that_holds_the_number():
    fixed = f.fix_attribution("q", "Revenue was 5,349 crore [S1]. Net debt was 1,214 crore [S1].", _result())
    assert fixed == "Revenue was 5,349 crore [S1]. Net debt was 1,214 crore [S1, S2]."


def test_a_sentence_with_an_invented_number_is_left_out_with_a_note():
    answer = "Revenue was 5,349 crore [S1]. Margins reached 48.7% [S1]. The board proposed a dividend [S2]."
    kept, n = f.drop_ungrounded("q", answer, _result())
    assert n == 1 and "48.7" not in kept and "5,349" in kept and "dividend" in kept and kept.endswith(f.REMOVED_NOTE)


def test_nothing_is_dropped_when_every_number_is_grounded_or_when_nothing_would_remain():
    ok = "Revenue was 5,349 crore and EBITDA 730 crore [S1]."
    assert f.drop_ungrounded("q", ok, _result()) == (ok, 0)
    only = "Margins reached 48.7% [S1]."
    assert f.drop_ungrounded("q", only, _result()) == (only, 0)


def test_only_cited_sources_are_returned_in_answer_order():
    assert [s["citation_id"] for s in f.cited_sources("Debt fell [S2]. Revenue rose [S1].", [S1, S2, S3])] == ["S2", "S1"]
    assert [s["citation_id"] for s in f.cited_sources("No labels here.", [S1, S2])] == ["S1", "S2"]


def test_excerpt_window_shows_the_supporting_text():
    passage = ("Directors' report and corporate history. " * 60) + "Single-issuer exposure must not exceed 10% of the portfolio. " + ("Other governance text. " * 40)
    win = f.support_window(passage, ["No single issuer may exceed 10% of the portfolio [S1]."], size=400)
    assert "must not exceed 10%" in win and len(win) <= 402
    assert f.support_window("short text", ["x"], size=400) == "short text"


def test_tables_and_headings_are_not_sentences():
    assert f.claims("## Summary\n| a | 1 |\n|---|---|\nRevenue rose. Debt fell.") == ["Revenue rose.", "Debt fell."]
