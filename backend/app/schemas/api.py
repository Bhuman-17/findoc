from __future__ import annotations

from typing import Any, Literal, Optional
from pydantic import BaseModel, Field

RouteType = Literal["CHAT", "RAG", "SQL", "HYBRID", "MCP", "HANDOFF", "GUARDRAIL"]


class QueryRequest(BaseModel):
    message: str = Field(min_length=1, max_length=8000)
    conversation_id: Optional[str] = None
    company_name: Optional[str] = None          # a company filter only when the caller names one (Phase 3 gate)
    fiscal_year: Optional[int] = None
    # Single-report scope. Retained for backwards compatibility with existing UI/history.
    document_id: Optional[str] = None
    # Cross-report scope. When 2+ IDs are supplied, FinDoc keeps each report isolated during
    # retrieval/SQL and fuses only the evidence at synthesis time.
    document_ids: list[str] = Field(default_factory=list)
    scope_mode: Optional[Literal["CURRENT", "COMPARE", "ALL", "AUTO"]] = "CURRENT"
    route_override: Optional[Literal["AUTO", "RAG", "SQL", "HYBRID", "MCP"]] = "AUTO"
    # Bounded UI context hints, never an authority to bypass document permissions.
    workspace_context: dict[str, Any] = Field(default_factory=dict)


class PublicResearchRequest(QueryRequest):
    research_provider: Literal['auto','tavily','exa','hybrid'] = 'auto'


class Citation(BaseModel):
    citation_id: str
    source_type: str
    title: str
    page_number: Optional[int] = None
    excerpt: Optional[str] = None
    source_ref: Optional[str] = None
    document_id: Optional[str] = None
    source_kind: Optional[str] = None
    sheet_name: Optional[str] = None
    row_start: Optional[int] = None
    row_end: Optional[int] = None
    table_id: Optional[str] = None


class EvidenceItem(BaseModel):
    evidence_id: str
    document_id: Optional[str] = None
    source_page: Optional[int] = None
    source_chunk_id: Optional[str] = None
    metric: str
    display_value: str
    raw_value: Optional[float] = None
    unit: Optional[str] = None
    period: Optional[str] = None
    source_type: str
    source: str
    formula: Optional[str] = None
    inputs: list[str] = []


class QueryResponse(BaseModel):
    ok: bool = True
    trace_id: str
    conversation_id: str
    route: RouteType
    router_confidence: float
    answer: str
    spoken_answer: Optional[str] = None
    fin: dict[str, Any] = {}
    citations: list[Citation] = []
    evidence: list[EvidenceItem] = []
    sql: Optional[str] = None
    sql_rows: list[dict[str, Any]] = []
    audit: dict[str, Any] = {}
    handoff: Optional[dict[str, Any]] = None
    financial_report: Optional[dict[str, Any]] = None
    # Chat UI: cards built from the answer's own sources, and suggested next questions.
    cards: list[dict[str, Any]] = []
    followups: list[str] = []


class ConversationCreate(BaseModel):
    title: Optional[str] = None
    company_name: str = "TechVision Corporation"


class ConversationSummary(BaseModel):
    conversation_id: str
    title: str
    company_name: str
    created_at: str
    updated_at: str


class HandoffRequest(BaseModel):
    trace_id: str
    conversation_id: Optional[str] = None
    query: str
    reason: str = "User requested expert review"
    context: dict[str, Any] = {}


class WatchlistRequest(BaseModel):
    document_id: str
    notes: Optional[str] = None


class BriefRequest(BaseModel):
    document_id: str
    brief_type: Literal["CFO", "INVESTOR", "CREDIT", "BOARD", "DUE_DILIGENCE"] = "CFO"


class AskTableRequest(BaseModel):
    document_id: str
    question: str = Field(min_length=1, max_length=4000)
    page_number: Optional[int] = None


class VoiceSpeakRequest(BaseModel):
    text: str = Field(min_length=1, max_length=2400)


class VoiceSessionRequest(BaseModel):
    mode: Literal["agent", "scribe"] = "agent"
