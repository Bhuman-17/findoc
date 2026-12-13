"""MASTER RUN 4, Phase 2b: what the composer receives (cutoff, near-duplicates, top-k, named document) and the
sentence check on every answer path. Offline."""
from __future__ import annotations

import inspect

from app.chat import faithfulness as fa
from app.core.settings import Settings, settings
from app.services.retrieval import fusion
from app.services.retrieval.fusion import Retrieved


def _r(uid, page, score, text):
    return Retrieved(chunk_uid=uid, text=text, score=score, source_filename="p.pdf", page_number=page, company_name="x",
                     fiscal_year=None, content_type="narrative", document_id="D")


def test_composer_gets_relevant_distinct_passages_only(monkeypatch):
    monkeypatch.setattr(settings, "retrieval_min_relative_score", 0.95)
    monkeypatch.setattr(settings, "retrieval_dedupe_similarity", 0.9)
    base = "single issuer exposure must not exceed ten percent of the portfolio for ordinary portfolios"
    ps = [_r("a", 1, 0.100, base), _r("b", 1, 0.099, base + " here"), _r("c", 2, 0.097, "sector limits twenty five percent per sector"),
          _r("d", 3, 0.060, "board of directors and roles")]
    out = fusion.precise(ps, 6)
    assert [p.chunk_uid for p in out] == ["a", "c"]                    # duplicate b and weak d are not sent
    assert [p.chunk_uid for p in fusion.precise(ps, 1)] == ["a"]
    monkeypatch.setattr(settings, "retrieval_min_relative_score", 2.0)
    assert [p.chunk_uid for p in fusion.precise(ps, 6)] == ["a"]       # the best passage is always kept


def test_defaults_and_named_documents():
    f = Settings.model_fields
    assert f["retrieval_min_relative_score"].default == 0.97 and f["retrieval_answer_top_k"].default == 6
    class N:
        def __init__(s, u, fn): s.metadata = {"document_id": u, "source_filename": fn}
    ns = [N("capstone-policy-03", "03_Regulatory_Compliance_Financial_Governance_Policy.pdf"), N("u1", "Infosys_results.pdf")]
    assert fusion.named_documents("What does policy 3 require for disclosures?", ns) == {"capstone-policy-03"}
    assert fusion.named_documents("What are the disclosure rules?", ns) == set()


def test_sentence_check_drops_unsupported_and_ungrounded_sentences():
    src = [{"citation_id": "S1", "source_type": "DOCUMENT", "title": "p",
            "excerpt": "AML/KYC Screening Log retained 5 years under FATF guidelines by the Compliance Officer."}]
    answer = ("AML/KYC screening logs are retained for 5 years under FATF [S1]. "
              "Quarterly revenue forecasts depend on management sentiment and macroeconomic momentum indicators [S1]. "
              "Breaches cost 37% of annual fees [S1].")
    text, info = fa.enforce("How long?", answer, src)
    assert "5 years" in text and "momentum" not in text and "37%" not in text
    assert info == {"dropped_number_sentences": 1, "dropped_unsupported_sentences": 1}


def test_sql_results_ground_numbers():
    text, info = fa.enforce("count", "There is 1 holding above 10%: US Treasury Bonds at 15.0% [D1].", [{"citation_id": "D1", "excerpt": "holdings"}],
                            [{"display_value": "US Treasury Bonds 15.0 Government"}])
    assert "15.0%" in text and info["dropped_number_sentences"] == 0


def test_every_answer_path_runs_the_check_and_records_composer_passages():
    from app.services import orchestrator_service as orch
    src = inspect.getsource(orch.FinDocOrchestrator.analyze)
    assert "_fa.enforce(message, answer, srcs, ev)" in src and 'audit["composer_passages"]' in src


def test_each_cited_sentence_gets_its_own_supporting_span():
    page = ("Intro text about the guide. " * 40) + "Single Issuer Limit: exposure must not exceed 10% of portfolio (5% for High Risk). " + \
           ("Middle filler on governance. " * 60) + "AML/KYC failure Critical Freeze account; suspend trading; regulator within 2 hours. " + ("Tail. " * 80)
    sents = ["The single issuer limit is 10% (5% for High Risk) [S1].", "An AML/KYC failure requires notifying the regulator within 2 hours [S1]."]
    out = fa.support_spans(page, sents, span=300, cap=1200)
    assert "10% of portfolio (5% for High Risk)" in out and "within 2 hours" in out and len(out) <= 1210
    assert fa.support_spans("short page", sents) == "short page"


def test_capstone_citations_show_what_the_answer_shows():
    import inspect
    from app.services import capstone_service as cs
    src = inspect.getsource(cs.answer)
    assert "excerpt=c.text[:3500]" in src and "_table(rows)[:2400]" in src and "'composer_passages'" in src
