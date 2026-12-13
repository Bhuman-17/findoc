from __future__ import annotations

from typing import Optional

from app.core.settings import settings
from app.services.llm_service import llm_service
from app.services.prompts import answer_prompt
from app.services.retrieval import FusionRetriever


import re as _re

_SIMPLE_START = _re.compile(r"^\s*(?:what(?:'s| is| was| are)?|which|who|when|where|how (?:much|many|long|often|soon|quickly)|at what)\b", _re.I)
_NOT_SIMPLE = _re.compile(r"\b(?:and|or|versus|vs\.?|compare\w*|explain\w*|why|assess\w*|evaluate\w*|analy[sz]\w*|summar\w*|"
                          r"list|all|each|every|trend\w*|over time|between|differ\w*|impact|risks?|outlook|discuss\w*|describe|elaborate)\b", _re.I)


def is_simple_fact(query: str) -> bool:
    """v1.2 fix 6: one direct question for one fact ("How long must AML/KYC screening logs be retained?").
    Multi-part, comparative, explanatory or listing questions are not simple. Wording only, never case IDs."""
    q = " ".join(str(query or "").split())
    return (bool(q) and q.count("?") <= 1 and len(q.split()) <= 16 and "," not in q and ";" not in q
            and bool(_SIMPLE_START.match(q)) and not _NOT_SIMPLE.search(q))


def answer_top_k(query: str) -> int:
    k = settings.retrieval_simple_fact_top_k
    return k if k and k > 0 and is_simple_fact(query) else settings.retrieval_answer_top_k


class RAGService:
    def __init__(self) -> None:
        self.retriever = FusionRetriever()

    def retrieve(
        self,
        query: str,
        company_name: str | None = None,
        fiscal_year: Optional[int] = None,
        document_id: str | None = None,
        top_k: int | None = None,
        owner_sub: str | None = None,
        allow_all: bool = False,
    ):
        # One selected report: its best passages from distinct pages are all evidence. The 0.97 relative
        # floor operates on RRF scores (rank 1 = 1/61, rank 3 = 1/63) and would otherwise keep a single
        # passage, so a wrong top page (e.g. a ratio-formula note) hid the table that holds the answer.
        return self.retriever.retrieve(
            query,
            top_k=top_k or answer_top_k(query),
            company_name=company_name,
            fiscal_year=fiscal_year,
            document_id=document_id,
            owner_sub=owner_sub,
            allow_all=allow_all,
            **({'apply_cutoff': False} if document_id else {}),
        )

    def evidence(
        self,
        query: str,
        company_name: str | None = None,
        fiscal_year: Optional[int] = None,
        document_id: str | None = None,
        owner_sub: str | None = None,
        allow_all: bool = False,
    ) -> dict:
        """Retrieve authorized evidence and citations without any model call."""
        chunks = self.retrieve(query, company_name, fiscal_year, document_id, owner_sub=owner_sub, allow_all=allow_all)
        citations = []
        context_parts = []
        for i, c in enumerate(chunks, start=1):
            from app.services.source_locations import fields,label
            location=fields(c)
            cid = f"S{i}"
            citations.append({
                "citation_id": cid,
                "source_type": "DOCUMENT",
                "title": c.source_filename,
                "page_number": c.page_number,
                "excerpt": c.text[:700],
                "source_ref": c.chunk_uid,
                "document_id": c.document_id,
                **location,
            })
            context_parts.append(f"[{cid}] {c.source_filename}, {label(location,c.page_number)}:\n{c.text}")
        return {"citations": citations, "chunks": [c.__dict__ for c in chunks], "context_parts": context_parts, "_raw": chunks}

    def answer(
        self,
        query: str,
        company_name: str | None = None,
        fiscal_year: Optional[int] = None,
        document_id: str | None = None,
        owner_sub: str | None = None,
        allow_all: bool = False,
        on_text=None,
    ) -> dict:
        found = self.evidence(query, company_name, fiscal_year, document_id, owner_sub, allow_all)
        chunks, citations, context_parts = found["_raw"], found["citations"], found["context_parts"]

        if not context_parts:
            return {
                "answer": "This report doesn't mention that." if document_id else "I could not find relevant evidence in the selected document scope.",
                "citations": [],
                "chunks": [],
            }

        user = f"Question: {query}\n\nDocument evidence:\n" + "\n\n".join(context_parts)
        try:
            answer = llm_service.complete(answer_prompt(), user, temperature=0.1,
                                          on_text=on_text, reasoning_effort=settings.chat_reasoning_effort or None)
        except Exception as exc:
            from app.services.provider_health import propagate
            propagate(exc,'rag_compose')
            answer = f"Based on the retrieved document evidence: {chunks[0].text} [S1]"
        return {"answer": answer, "citations": citations, "chunks": found["chunks"]}


rag_service = RAGService()
