from __future__ import annotations

import logging
import math
import re
from threading import Lock
from contextvars import copy_context
from concurrent.futures import ThreadPoolExecutor
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Any, Optional

from sqlalchemy import select

from app.core.settings import settings
from app.db.models import DocumentChunk, DocumentRecord
from app.db.session import SessionLocal
from app.services.performance import timed


_BM25_LOCK = Lock()
_BM25_CACHE = {}
RERANK_WEIGHT = 0.035


class _TTLCache:
    """Small in-process LRU with expiry: per user + question + passage set, so a session's repeat or follow-up retrieval
    does not pay for a second rerank call. Holds relevance scores only, never passage text."""

    def __init__(self, size: int = 256, ttl: float = 1800.0):
        from collections import OrderedDict
        self.size, self.ttl, self.items, self.lock = size, ttl, OrderedDict(), Lock()

    def get(self, key):
        import time
        with self.lock:
            hit = self.items.get(key)
            if not hit or hit[0] < time.monotonic():
                self.items.pop(key, None)
                return None
            self.items.move_to_end(key)
            return hit[1]

    def put(self, key, value):
        import time
        with self.lock:
            self.items[key] = (time.monotonic() + self.ttl, value)
            self.items.move_to_end(key)
            while len(self.items) > self.size:
                self.items.popitem(last=False)


_RERANK_CACHE = _TTLCache()
_RERANK_POOL = ThreadPoolExecutor(max_workers=2, thread_name_prefix="findoc-rerank")


_WORDS = re.compile(r"[a-z0-9]{3,}")


def precise(passages: list, top_k: int) -> list:
    """Context precision (2b): what the composer receives. Near-duplicate passages (word overlap above
    retrieval_dedupe_similarity) are dropped; passages scoring below retrieval_min_relative_score of the best are
    dropped (the best passage is always kept); at most top_k remain."""
    if not passages:
        return []
    if not all(hasattr(p, "text") and isinstance(getattr(p, "score", None), (int, float)) for p in passages):
        return list(passages)[:top_k]                   # unscored items (custom expansions): plain top-k
    kept, sets = [], []
    for p in passages:
        words = set(_WORDS.findall(str(p.text or "").lower()))
        if any(len(words & s) / max(1, len(words | s)) > settings.retrieval_dedupe_similarity for s in sets):
            continue
        kept.append(p); sets.append(words)
    best = max(p.score for p in kept)
    floor = settings.retrieval_min_relative_score * best if best > 0 else 0.0
    out = [p for i, p in enumerate(kept) if i == 0 or p.score >= floor]
    return out[:top_k]


_DOC_NUM = re.compile(r"\b(?:polic(?:y|ies)|doc(?:ument)?|friis-doc-)\s*(?:no\.?\s*|number\s*|#\s*)?0*(\d{1,3})\b", re.I)


def named_documents(query: str, nodes) -> set:
    """Document ids the question names: 'policy 03', 'document 3', 'FRIIS-DOC-003', or a document title written out
    (at least three words of the title, in order). Empty when it names none (no restriction)."""
    q = " ".join(str(query or "").lower().split())
    ids, out = {}, set()
    for n in nodes:
        md = getattr(n, "metadata", {}) or {}
        uid = str(md.get("document_id") or "")
        if uid and uid not in ids:
            ids[uid] = str(md.get("source_filename") or "")
    nums = {int(m.group(1)) for m in _DOC_NUM.finditer(q)}
    for uid, fname in ids.items():
        lead = re.match(r"\s*0*(\d{1,3})[_\s-]", fname)
        tail = re.search(r"-0*(\d{1,3})$", uid)
        num = int(lead.group(1)) if lead else (int(tail.group(1)) if tail else None)
        if num is not None and num in nums:
            out.add(uid); continue
        title = " ".join(re.sub(r"^\d+[_\s-]*|\.pdf$", "", fname, flags=re.I).replace("_", " ").replace("&", "and").lower().split())
        if len(title.split()) >= 3 and title in q.replace("&", "and"):
            out.add(uid)
    return out


def diversify(candidates, k: int, ratio: float = 0.6):
    """Recall (2.5): first one passage per distinct (document, page) among candidates scoring at least `ratio` of the
    best, so one long page or one document cannot crowd out the others; then fill the rest by score. Weak passages
    are never promoted above the threshold."""
    if len(candidates) <= k:
        return list(candidates)
    best = candidates[0][2] if candidates[0][2] > 0 else 0.0
    picked, seen, chosen = [], set(), set()
    for uid, node, score in candidates:
        md = getattr(node, "metadata", {}) or {}
        key = (str(md.get("document_id") or ""), md.get("page_number"))
        if key in seen or score < ratio * best:
            continue
        seen.add(key)
        picked.append((uid, node, score))
        chosen.add(uid)
        if len(picked) == k:
            return picked
    picked += [c for c in candidates if c[0] not in chosen][: k - len(picked)]
    return picked


def rerank_cache_key(owner: Optional[str], query: str, pool) -> str:
    from hashlib import sha256
    h = sha256()
    h.update(f"{owner or ''}\x1f{' '.join(str(query or '').lower().split())}".encode())
    for uid, node, _ in pool:
        h.update(f"\x1f{uid}:{sha256(node.get_content().encode()).hexdigest()[:16]}".encode())
    return h.hexdigest()

logger = logging.getLogger(__name__)


@dataclass
class Retrieved:
    chunk_uid: str
    text: str
    score: float
    source_filename: str
    page_number: Optional[int]
    company_name: str
    fiscal_year: Optional[int]
    content_type: str
    document_id: str
    section: Optional[str] = None
    metadata: dict[str, Any] = field(default_factory=dict)


_FINANCIAL_EXPANSIONS: dict[str, tuple[str, ...]] = {
    "revenue": ("sales", "turnover", "gross revenue", "operating revenue"),
    "sales": ("revenue", "turnover"),
    "ebitda": ("earnings before interest taxes depreciation amortization", "operating performance"),
    "ebit": ("operating income", "operating profit"),
    "operating profit": ("operating income", "ebit"),
    "net profit": ("net income", "profit after tax", "pat"),
    "profit after tax": ("net income", "pat"),
    "capex": ("capital expenditure", "capital expenditures", "capital spending"),
    "free cash flow": ("operating cash flow", "capital expenditure", "fcf"),
    "debt": ("borrowings", "gross debt", "net debt", "finance costs"),
    "cash": ("cash and cash equivalents", "liquidity"),
    "margin": ("profitability", "gross margin", "operating margin", "ebitda margin"),
    "risk": ("principal risks", "risk factors", "uncertainty", "exposure"),
    "segment": ("business segment", "segment revenue", "business mix"),
    "outlook": ("guidance", "management commentary", "forward looking"),
    "subscriber": ("subscribers", "customer base", "arpu"),
}

_NUMERIC_HINTS = {
    "revenue", "sales", "profit", "income", "ebitda", "ebit", "margin", "cash", "debt", "assets",
    "liabilities", "equity", "eps", "capex", "expenditure", "ratio", "growth", "percent", "percentage",
    "how much", "quarter", "fy", "q1", "q2", "q3", "q4", "1h", "2h", "segment", "₹", "$", "usd", "inr",
}

_BROAD_HINTS = {"summarize", "summary", "overview", "explain", "why", "drivers", "factors", "strategy", "outlook", "risks"}


def _authorized_vector_query(statement,table,**kwargs):
    # LlamaIndex reserves metadata.document_id and can replace it with 'None'.
    # Canonical stored chunk IDs are the source/scope boundary instead.
    return statement.where(table.node_id.in_(kwargs.get('authorized_node_ids') or []))


def expand_financial_query(query: str) -> list[str]:
    """Generate a few deterministic finance-aware retrieval variants.

    Dense retrieval alone often misses source wording (e.g. a user asks for "sales"
    while the report uses "gross revenue"). The variants are intentionally small so
    they improve recall without flooding the index with generic terms.
    """
    q = " ".join((query or "").split())
    lower = q.lower()
    variants = [q]
    additions: list[str] = []
    for term, synonyms in _FINANCIAL_EXPANSIONS.items():
        if term in lower:
            additions.extend(synonyms)
    if additions:
        variants.append(q + " | " + " ".join(dict.fromkeys(additions)))
    # Financial statement / table variant for numeric questions.
    if any(term in lower for term in _NUMERIC_HINTS):
        variants.append(q + " financial statement table disclosed reported period amount")
    # Footnote/MD&A variant for causal questions.
    if any(term in lower for term in {"why", "driver", "drivers", "reason", "factors", "changed", "increase", "decrease"}):
        variants.append(q + " management commentary drivers reasons footnote discussion")
    return list(dict.fromkeys(v for v in variants if v.strip()))[:3]


class FusionRetriever:
    """Large-document retrieval: query expansion + BM25 + pgvector + rerank + hierarchy.

    The persisted chunk hierarchy contains page parents and smaller leaf chunks.
    Only leaves participate in BM25/vector retrieval; after ranking, FinDoc expands
    the winning leaves with neighboring or parent context when useful. This avoids
    indexing duplicate full pages while still restoring the context that semantic
    chunking can otherwise lose.
    """

    def __init__(self,document_ids=None):
        self.document_ids=tuple(document_ids or ())
        self._vector_transport=None
        self._vector_transport_lock=Lock()

    def _index(self):
        # Reuse only the provider/DB transport. Results, owner gates and filters
        # are rebuilt for every retrieval, including permission revocation.
        if self._vector_transport is None:
            with self._vector_transport_lock:
                if self._vector_transport is None:
                    from llama_index.core import VectorStoreIndex
                    from app.core.model_provider import llama_embeddings
                    from llama_index.vector_stores.postgres import PGVectorStore
                    from app.services.embedding_cache import embedding_cache
                    embed=llama_embeddings(embeddings_cache=embedding_cache())
                    store=PGVectorStore.from_params(database=settings.db_name,host=settings.db_host,
                        password=settings.db_password,port=settings.db_port,user=settings.db_user,
                        table_name=settings.vector_table,embed_dim=settings.embed_dim,
                        customize_query_fn=_authorized_vector_query)
                    self._vector_transport=VectorStoreIndex.from_vector_store(store,embed_model=embed)
        return self._vector_transport

    def _rows(
        self,
        company_name: str | None = None,
        fiscal_year: int | None = None,
        document_id: str | None = None,
        owner_sub: str | None = None,
        allow_all: bool = False,
        limit: int | None = None,
    ) -> list[DocumentChunk]:
        with SessionLocal() as db:
            stmt = select(DocumentChunk).join(DocumentRecord, DocumentRecord.document_uid == DocumentChunk.document_uid)
            if self.document_ids:stmt=stmt.where(DocumentChunk.document_uid.in_(self.document_ids))
            if document_id:
                stmt = stmt.where(DocumentChunk.document_uid == document_id)
            elif company_name:
                stmt = stmt.where(DocumentChunk.company_name == company_name)
            if owner_sub and not allow_all:
                stmt = stmt.where((DocumentRecord.owner_sub == owner_sub) | (DocumentRecord.owner_sub == "demo-public"))
            if fiscal_year and not document_id:
                stmt = stmt.where(DocumentChunk.fiscal_year == fiscal_year)
            stmt = stmt.order_by(DocumentChunk.page_number, DocumentChunk.id)
            if limit is not None:
                stmt = stmt.limit(max(0, limit))
            rows = list(db.scalars(stmt).all())
        return rows

    def _nodes(
        self,
        company_name: str | None = None,
        fiscal_year: int | None = None,
        document_id: str | None = None,
        owner_sub: str | None = None,
        allow_all: bool = False,
        limit: int | None = None,
    ):
        from llama_index.core.schema import TextNode

        rows = self._rows(company_name, fiscal_year, document_id, owner_sub, allow_all, **({"limit": limit} if limit is not None else {}))
        nodes = []
        for r in rows:
            md = dict(r.metadata_json or {})
            if md.get("chunk_level") == "page_parent" or r.content_type == "page_parent":
                continue
            md.update({
                "document_id": r.document_uid,
                "source_filename": r.source_filename,
                "page_number": r.page_number,
                "company_name": r.company_name,
                "fiscal_year": r.fiscal_year,
                "content_type": r.content_type,
                "section": r.section,
            })
            nodes.append(TextNode(text=r.chunk_text, id_=r.chunk_uid, metadata=md))
        return nodes

    @timed('retrieval_bm25')
    def _bm25(self, query: str, nodes, top_k: int):
        if not nodes:
            return []
        try:
            from llama_index.retrievers.bm25 import BM25Retriever
            import hashlib
            # Current nodes have already been authorized; content changes invalidate reuse.
            key = tuple((n.node_id, hashlib.sha256((n.get_content() + repr(n.metadata)).encode()).hexdigest()) for n in nodes)
            with _BM25_LOCK:
                retriever = _BM25_CACHE.get(key)
                if retriever is None:
                    retriever = BM25Retriever.from_defaults(nodes=nodes, similarity_top_k=min(top_k, len(nodes)))
                    if len(nodes) <= max(0, settings.warmup_retrieval_max_chunks):
                        _BM25_CACHE.clear()
                        _BM25_CACHE[key] = retriever
                retriever.similarity_top_k = min(top_k, len(nodes))
                return retriever.retrieve(query)
        except Exception as exc:
            logger.warning("LlamaIndex BM25 unavailable: %s", exc)
            q = {x.lower() for x in re.findall(r"[A-Za-z0-9%]+", query) if len(x) > 2}
            scored = []
            for n in nodes:
                text = n.get_content().lower()
                words = set(re.findall(r"[A-Za-z0-9%]+", text))
                score = len(q & words) / max(1, len(q))
                if score:
                    scored.append((score, n))
            return [type("Scored", (), {"node": n, "score": s}) for s, n in sorted(scored, reverse=True)[:top_k]]

    @timed('retrieval_vector')
    def _vector(
        self,
        query: str,
        top_k: int,
        company_name: str | None,
        fiscal_year: int | None,
        document_id: str | None,
        owner_sub: str | None = None,
        allow_all: bool = False,
    ):
        try:
            from llama_index.core import VectorStoreIndex
            from llama_index.core.vector_stores import ExactMatchFilter, MetadataFilters
            from app.core.model_provider import llama_embeddings
            from llama_index.vector_stores.postgres import PGVectorStore

            if not settings.model_configured:
                return []
            if owner_sub and not allow_all and not document_id and not self.document_ids:
                # Older pgvector rows do not carry owner metadata. Avoid cross-user leakage
                # on company-wide fallback retrieval; BM25 still runs against owner-filtered SQL rows.
                return []
            if owner_sub and not allow_all and document_id:
                with SessionLocal() as db:
                    allowed = db.scalar(select(DocumentRecord.document_uid).where(
                        DocumentRecord.document_uid == document_id,
                        (DocumentRecord.owner_sub == owner_sub) | (DocumentRecord.owner_sub == "demo-public"),
                    ))
                if not allowed:
                    return []
            if self.document_ids:
                with SessionLocal() as db:
                    statement=select(DocumentRecord.document_uid).where(DocumentRecord.document_uid.in_(self.document_ids))
                    if owner_sub and not allow_all:
                        statement=statement.where((DocumentRecord.owner_sub==owner_sub)|(DocumentRecord.owner_sub=='demo-public'))
                    allowed=set(db.scalars(statement))
                if set(self.document_ids)-allowed:return []
            chunks=self._rows(company_name,fiscal_year,document_id,owner_sub,allow_all)
            authorized_ids=[c.chunk_uid for c in chunks]
            if not authorized_ids:return []
            index = self._index()
            kwargs: dict[str, Any] = {"similarity_top_k": top_k,
                "vector_store_kwargs":{'authorized_node_ids':authorized_ids}}
            return index.as_retriever(**kwargs).retrieve(query)
        except Exception as exc:
            from app.services.provider_health import propagate
            propagate(exc,"query_embedding")
            logger.warning("Vector retrieval unavailable; BM25 remains active: %s", type(exc).__name__)
            return []

    @staticmethod
    def _lexical_bonus(query: str, node) -> float:
        q = query.lower()
        text = node.get_content().lower()
        md = getattr(node, "metadata", {}) or {}
        q_terms = {x for x in re.findall(r"[a-z0-9%]+", q) if len(x) > 2}
        t_terms = set(re.findall(r"[a-z0-9%]+", text))
        coverage = len(q_terms & t_terms) / max(1, len(q_terms))
        bonus = coverage * 0.018
        section = str(md.get("section") or "").lower()
        if section and any(token in section for token in q_terms):
            bonus += 0.008
        parser = str(md.get("parser") or "")
        tabular = md.get("content_type") == "table" or (parser.endswith("ocr_unverified") and "|" in text)
        if any(term in q for term in _NUMERIC_HINTS) and tabular:
            bonus += 0.014
        if ("chart" in q or "figure" in q or "graph" in q) and (md.get("content_type") == "visual" or parser == "chart_image_values"):
            bonus += 0.016
        return bonus

    def _llm_rerank(self, query: str, candidates: list[tuple[str, Any, float]]) -> list[tuple[str, Any, float]]:
        """Model rerank of the top pool (2.3): bounded boost on top of hybrid RRF, a time budget so research latency stays
        inside its SLO, and a per-session cache (same user + question + passages = no second model call)."""
        if not settings.retrieval_llm_rerank or not candidates or not settings.model_configured:
            return candidates
        pool = candidates[: max(4, settings.retrieval_rerank_pool)]
        from app.db.scope import PRINCIPAL
        key = rerank_cache_key(PRINCIPAL.get(), query, pool)
        rel = _RERANK_CACHE.get(key)
        if rel is None:
            excerpt_len = 1100 if len(pool) <= 14 else 700          # a larger pool sends shorter excerpts
            payload = []
            for uid, node, score in pool:
                md = getattr(node, "metadata", {}) or {}
                excerpt = node.get_content().replace("\x00", " ")[:excerpt_len]
                payload.append(
                    f"ID={uid} | page={md.get('page_number')} | type={md.get('content_type')} | section={md.get('section')}\n{excerpt}"
                )

            def call():
                from app.services.llm_service import llm_service
                return llm_service.json(
                    """You rerank retrieved financial-report evidence. Prefer the exact period, metric, table row, footnote, segment, or management explanation requested. A table containing the requested number outranks generic narrative; a management/footnote passage explaining the number outranks unrelated numeric mentions. Do not answer the question. Return JSON only: {\"ranking\":[{\"id\":\"chunk id\",\"relevance\":0..1}]} using only supplied IDs.""",
                    f"Question: {query}\n\nCandidates:\n\n" + "\n\n".join(payload),
                )
            try:
                obj = _RERANK_POOL.submit(copy_context().run, call).result(timeout=settings.retrieval_rerank_timeout_s)
            except TimeoutError:
                # This is the optional optimization's local future budget, not an API timeout.
                logger.debug("Optional reranking time budget elapsed; hybrid order retained")
                return candidates
            except Exception as exc:
                from app.services.provider_health import propagate
                propagate(exc,"reranker")
                logger.info("Financial LLM reranker skipped; deterministic rank retained: %s", type(exc).__name__)
                return candidates
            ids = {uid for uid, _, _ in pool}
            rel = {}
            for item in (obj.get("ranking") or []) if isinstance(obj, dict) else []:
                try:
                    if str(item.get("id")) in ids:
                        rel[str(item.get("id"))] = max(0.0, min(1.0, float(item.get("relevance", 0.0))))
                except (TypeError, ValueError, AttributeError):
                    continue
            _RERANK_CACHE.put(key, rel)
        # Preserve the hybrid retrieval signal and use model relevance as a bounded boost.
        rescored = [(uid, node, score + rel.get(uid, 0.0) * RERANK_WEIGHT) for uid, node, score in candidates]
        return sorted(rescored, key=lambda x: x[2], reverse=True)

    def _expand_context(self, selected: list[tuple[str, Any, float]], query: str) -> list[Retrieved]:
        if not selected:
            return []
        document_ids = {str((getattr(n, "metadata", {}) or {}).get("document_id") or "") for _, n, _ in selected}
        document_ids.discard("")
        rows: list[DocumentChunk] = []
        if document_ids:
            with SessionLocal() as db:
                rows = list(db.scalars(
                    select(DocumentChunk).where(DocumentChunk.document_uid.in_(document_ids)).order_by(DocumentChunk.page_number, DocumentChunk.id)
                ).all())
        by_uid = {r.chunk_uid: r for r in rows}
        page_leaves: dict[tuple[str, Optional[int]], list[DocumentChunk]] = defaultdict(list)
        for row in rows:
            md = row.metadata_json or {}
            if md.get("chunk_level") != "page_parent" and row.content_type != "page_parent":
                page_leaves[(row.document_uid, row.page_number)].append(row)
        for key in page_leaves:
            page_leaves[key].sort(key=lambda r: int((r.metadata_json or {}).get("chunk_index", r.id)))

        broad = any(x in query.lower() for x in _BROAD_HINTS)
        output: list[Retrieved] = []
        used_pages: dict[tuple[str, Optional[int]], int] = defaultdict(int)
        max_chars = max(5000, settings.retrieval_max_context_chars)
        total_chars = 0

        for uid, node, score in selected:
            md = dict(getattr(node, "metadata", {}) or {})
            doc_id = str(md.get("document_id") or "")
            page = md.get("page_number")
            page_key = (doc_id, page)
            if used_pages[page_key] >= 3:
                continue
            used_pages[page_key] += 1

            base_text = node.get_content()
            context_text = base_text
            row = by_uid.get(uid)
            if row:
                row_md = row.metadata_json or {}
                parent_uid = row_md.get("parent_uid")
                parent = by_uid.get(parent_uid) if parent_uid else None
                if broad and parent and len(parent.chunk_text) <= 9000:
                    context_text = parent.chunk_text
                else:
                    siblings = page_leaves.get(page_key, [])
                    try:
                        idx = siblings.index(row)
                    except ValueError:
                        idx = -1
                    if idx >= 0 and settings.retrieval_neighbor_window > 0:
                        start = max(0, idx - settings.retrieval_neighbor_window)
                        end = min(len(siblings), idx + settings.retrieval_neighbor_window + 1)
                        pieces = [siblings[j].chunk_text for j in range(start, end)]
                        merged = "\n\n".join(dict.fromkeys(pieces))
                        if len(merged) <= 9000:
                            context_text = merged

            if total_chars and total_chars + len(context_text) > max_chars:
                continue
            total_chars += len(context_text)
            output.append(Retrieved(
                chunk_uid=uid,
                text=context_text,
                score=score,
                source_filename=str(md.get("source_filename", "Unknown source")),
                page_number=page,
                company_name=str(md.get("company_name", "Unknown")),
                fiscal_year=md.get("fiscal_year"),
                content_type=str(md.get("content_type", "narrative")),
                document_id=doc_id,
                section=md.get("section"),
                metadata=md,
            ))
        return output

    @timed('retrieval_total')
    def retrieve(
        self,
        query: str,
        top_k: int | None = None,
        company_name: str | None = None,
        fiscal_year: int | None = None,
        document_id: str | None = None,
        owner_sub: str | None = None,
        allow_all: bool = False,
        use_model_rerank: bool = True,
        apply_cutoff: bool = True,
    ) -> list[Retrieved]:
        top_k = top_k or settings.retrieval_answer_top_k
        candidate_k = max(top_k * 2, settings.retrieval_candidate_k)
        nodes = self._nodes(company_name, fiscal_year, document_id, owner_sub, allow_all)
        if not nodes:
            return []
        named = named_documents(query, nodes)            # 2b: "policy 03", "FRIIS-DOC-003" or a full document title
        if named:
            nodes = [n for n in nodes if str((getattr(n, "metadata", {}) or {}).get("document_id") or "") in named]
        # SQL ownership is authoritative even for stale/mislabelled vector rows.
        # Reuse the authorized SQL text, never an external node's private payload.
        authorized_nodes = {node.node_id: node for node in nodes}
        from app.services import cache_service as cache
        from app.db.scope import PRINCIPAL
        from hashlib import sha256
        import json
        cache_identity=None
        if owner_sub and PRINCIPAL.get()==owner_sub and not allow_all and cache.enabled():
            # Read/authorize current SQL nodes FIRST. Cache IDs/scores only, not
            # private passages. Changed text/permissions/source set invalidates.
            revision=sha256(json.dumps(sorted((uid,node.get_content(),node.metadata)
                for uid,node in authorized_nodes.items()),sort_keys=True,default=str).encode()).hexdigest()
            cache_identity={'query':query,'sources':revision,'company':company_name,'year':fiscal_year,
                'document':document_id,'top_k':top_k,'candidate_k':candidate_k,
                'rerank':use_model_rerank and settings.retrieval_llm_rerank,
                'pool':settings.retrieval_rerank_pool,'model':settings.llm_model,
                'endpoint':sha256(settings.model_endpoint.encode()).hexdigest(),'api_version':settings.provider_version,
                'embedding':settings.embedding_model,'version':cache.code_version(__file__)}
            cached=cache.get('retrieval-ranking',cache_identity,owner=owner_sub)
            if isinstance(cached,list) and all(isinstance(r,list) and len(r)==2 and r[0] in authorized_nodes
                and isinstance(r[1],(int,float)) and math.isfinite(r[1]) for r in cached):
                selected=[(uid,authorized_nodes[uid],score) for uid,score in cached]
                return precise(self._expand_context(selected,query),top_k) if apply_cutoff else self._expand_context(selected,query)[:top_k]

        # Weighted Reciprocal Rank Fusion (RRF) combines lexical and dense rankings
        # across the finance-aware query variants without requiring comparable raw scores.
        score_map: dict[str, float] = defaultdict(float)
        node_map: dict[str, Any] = {}
        variants = expand_financial_query(query)
        # Independent dense variants overlap; preserve identical RRF order/weights.
        # Each worker gets its own copy of request ownership and timing context.
        with ThreadPoolExecutor(max_workers=min(3,len(variants)),thread_name_prefix='findoc-retrieval') as pool:
            vectors=[pool.submit(copy_context().run,self._vector,variant,
                top_k=min(candidate_k,len(nodes)),company_name=company_name,fiscal_year=fiscal_year,
                document_id=document_id,owner_sub=owner_sub,allow_all=allow_all) for variant in variants]
            for variant_index, (variant,future) in enumerate(zip(variants,vectors,strict=True)):
                variant_weight = 1.0 if variant_index == 0 else 0.72
                bm25 = self._bm25(variant, nodes, top_k=min(candidate_k, len(nodes)))
                vector = future.result()
                for source_weight, result_set in ((settings.retrieval_bm25_weight, bm25), (settings.retrieval_vector_weight, vector)):
                    for rank, item in enumerate(result_set, start=1):
                        node = getattr(item, "node", item)
                        uid = getattr(node, "node_id", None) or getattr(node, "id_", None)
                        if not uid or uid not in authorized_nodes:
                            continue
                        node_map[uid] = authorized_nodes[uid]
                        score_map[uid] += variant_weight * source_weight * (1.0 / (60 + rank))

        if not score_map:
            return []

        candidates: list[tuple[str, Any, float]] = []
        for uid, base_score in score_map.items():
            node = node_map[uid]
            score = base_score + self._lexical_bonus(query, node)
            if math.isfinite(score):
                candidates.append((uid, node, score))
        candidates.sort(key=lambda x: x[2], reverse=True)
        candidates = self._llm_rerank(query, candidates[:candidate_k]) if use_model_rerank else candidates[:candidate_k]

        # Keep a little headroom before hierarchy expansion/diversification.
        selected = diversify(candidates, top_k + 4)                 # 2.5: cover distinct pages / documents first
        if cache_identity is not None:
            cache.put('retrieval-ranking',cache_identity,[[uid,score] for uid,_,score in selected],ttl=300,owner=owner_sub)
        expanded = self._expand_context(selected, query)
        return precise(expanded, top_k) if apply_cutoff else expanded[:top_k]
