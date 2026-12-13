from __future__ import annotations

from datetime import datetime
from typing import Optional

from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Integer, JSON, String, Text, func, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base


class UserMemory(Base):
    __tablename__ = 'findoc_user_memory'
    __table_args__ = (UniqueConstraint('owner_sub','kind','key',name='uq_findoc_user_memory_owner_kind_key'),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    owner_sub: Mapped[str] = mapped_column(String(255), index=True, nullable=False)
    kind: Mapped[str] = mapped_column(String(16), nullable=False)
    key: Mapped[str] = mapped_column(String(80), nullable=False)
    value: Mapped[str] = mapped_column(Text, nullable=False)
    source_conversation_uid: Mapped[Optional[str]] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True),server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True),server_default=func.now(),onupdate=func.now())


class ChatCheckpoint(Base):
    """v1.1 (mentor M-01): LangGraph conversation-memory checkpoints, one thread per conversation (thread_id =
    conversation_uid), owner-scoped with forced row-level security. Holds the windowed buffer, rolling summary,
    chat state and any pending offer; never documents or evidence."""
    __tablename__ = 'findoc_chat_checkpoints'
    __table_args__ = (UniqueConstraint('owner_sub', 'conversation_uid', 'checkpoint_id', name='uq_findoc_chat_checkpoint'),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    owner_sub: Mapped[str] = mapped_column(String(255), index=True, nullable=False)
    conversation_uid: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    checkpoint_id: Mapped[str] = mapped_column(String(64), nullable=False)
    parent_id: Mapped[Optional[str]] = mapped_column(String(64))
    step: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    checkpoint: Mapped[dict] = mapped_column(JSON, nullable=False)
    meta: Mapped[dict] = mapped_column(JSON, nullable=False)
    size_bytes: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Conversation(Base):
    __tablename__ = "findoc_conversations"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    conversation_uid: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    user_sub: Mapped[str] = mapped_column(String(255), index=True)
    title: Mapped[str] = mapped_column(String(255), default="New financial analysis")
    company_name: Mapped[str] = mapped_column(String(255), default="TechVision Corporation")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())
    messages: Mapped[list["Message"]] = relationship(back_populates="conversation", cascade="all, delete-orphan")


class Message(Base):
    __tablename__ = "findoc_messages"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    conversation_id: Mapped[int] = mapped_column(ForeignKey("findoc_conversations.id", ondelete="CASCADE"), index=True)
    role: Mapped[str] = mapped_column(String(20))
    content: Mapped[str] = mapped_column(Text)
    route: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)
    payload: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    conversation: Mapped[Conversation] = relationship(back_populates="messages")


class DocumentRecord(Base):
    __tablename__ = "findoc_documents"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    document_uid: Mapped[str] = mapped_column(String(80), unique=True, index=True)
    owner_sub: Mapped[Optional[str]] = mapped_column(String(255), nullable=True, index=True)
    filename: Mapped[str] = mapped_column(String(500))
    stored_path: Mapped[str] = mapped_column(String(1000))
    company_name: Mapped[str] = mapped_column(String(255), default="Unknown")
    fiscal_year: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    file_type: Mapped[str] = mapped_column(String(30))
    page_count: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    chunk_count: Mapped[int] = mapped_column(Integer, default=0)
    vector_indexed: Mapped[bool] = mapped_column(Boolean, default=False)
    status: Mapped[str] = mapped_column(String(30), default="processed")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class DocumentChunk(Base):
    __tablename__ = "findoc_document_chunks"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    chunk_uid: Mapped[str] = mapped_column(String(120), unique=True, index=True)
    document_uid: Mapped[str] = mapped_column(String(80), index=True)
    chunk_text: Mapped[str] = mapped_column(Text)
    company_name: Mapped[str] = mapped_column(String(255), index=True)
    fiscal_year: Mapped[Optional[int]] = mapped_column(Integer, nullable=True, index=True)
    page_number: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    section: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    content_type: Mapped[str] = mapped_column(String(40), default="narrative")
    source_filename: Mapped[str] = mapped_column(String(500))
    metadata_json: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)


class QueryAudit(Base):
    __tablename__ = "findoc_query_audit"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    trace_id: Mapped[str] = mapped_column(String(80), index=True)
    user_sub: Mapped[str] = mapped_column(String(255), index=True)
    query: Mapped[str] = mapped_column(Text)
    route: Mapped[str] = mapped_column(String(20))
    router_confidence: Mapped[float] = mapped_column(Float, default=0.0)
    latency_ms: Mapped[float] = mapped_column(Float, default=0.0)
    numerical_verified: Mapped[bool] = mapped_column(Boolean, default=False)
    citation_verified: Mapped[bool] = mapped_column(Boolean, default=False)
    handoff_triggered: Mapped[bool] = mapped_column(Boolean, default=False)
    details: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class HumanHandoff(Base):
    __tablename__ = "findoc_handoffs"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    reference_id: Mapped[str] = mapped_column(String(80), unique=True, index=True)
    trace_id: Mapped[str] = mapped_column(String(80), index=True)
    user_sub: Mapped[str] = mapped_column(String(255))
    query: Mapped[str] = mapped_column(Text)
    reason: Mapped[str] = mapped_column(String(500))
    status: Mapped[str] = mapped_column(String(30), default="open")
    context_json: Mapped[dict] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

class DocumentMetric(Base):
    __tablename__ = "findoc_document_metrics"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    document_uid: Mapped[str] = mapped_column(String(80), index=True)
    company_name: Mapped[str] = mapped_column(String(255), index=True)
    fiscal_year: Mapped[Optional[int]] = mapped_column(Integer, nullable=True, index=True)
    metric_name: Mapped[str] = mapped_column(String(160), index=True)
    metric_group: Mapped[str] = mapped_column(String(80), default="financial")
    raw_value: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    unit: Mapped[str] = mapped_column(String(40), default="USD")
    source_page: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    formula: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    is_derived: Mapped[bool] = mapped_column(Boolean, default=False)
    metadata_json: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)

class DocumentSegment(Base):
    __tablename__ = "findoc_document_segments"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    document_uid: Mapped[str] = mapped_column(String(80), index=True)
    company_name: Mapped[str] = mapped_column(String(255), index=True)
    fiscal_year: Mapped[Optional[int]] = mapped_column(Integer, nullable=True, index=True)
    segment_name: Mapped[str] = mapped_column(String(180), index=True)
    revenue: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    growth_pct: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    source_page: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    period: Mapped[Optional[str]] = mapped_column(String(80), nullable=True)
    currency: Mapped[str] = mapped_column(String(20), default="other")
    metadata_json: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)

class DocumentRisk(Base):
    __tablename__ = "findoc_document_risks"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    document_uid: Mapped[str] = mapped_column(String(80), index=True)
    risk_title: Mapped[str] = mapped_column(String(220))
    risk_category: Mapped[str] = mapped_column(String(100), default="Financial / Operating")
    severity: Mapped[str] = mapped_column(String(30), default="Medium")
    source_page: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    excerpt: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

class DocumentQuality(Base):
    __tablename__ = "findoc_document_quality"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    document_uid: Mapped[str] = mapped_column(String(80), unique=True, index=True)
    parser: Mapped[str] = mapped_column(String(80), default="LlamaParse Agentic")
    pages: Mapped[int] = mapped_column(Integer, default=0)
    chunks: Mapped[int] = mapped_column(Integer, default=0)
    metric_count: Mapped[int] = mapped_column(Integer, default=0)
    segment_count: Mapped[int] = mapped_column(Integer, default=0)
    risk_count: Mapped[int] = mapped_column(Integer, default=0)
    years_json: Mapped[Optional[list]] = mapped_column(JSON, nullable=True)
    warnings_json: Mapped[Optional[list]] = mapped_column(JSON, nullable=True)
    completeness_score: Mapped[float] = mapped_column(Float, default=0.0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class IngestionJob(Base):
    __tablename__ = "findoc_ingestion_jobs"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    job_uid: Mapped[str] = mapped_column(String(80), unique=True, index=True)
    user_sub: Mapped[str] = mapped_column(String(255), index=True)
    filename: Mapped[str] = mapped_column(String(500))
    stored_path: Mapped[str] = mapped_column(String(1000))
    status: Mapped[str] = mapped_column(String(30), default="queued", index=True)
    stage: Mapped[str] = mapped_column(String(40), default="uploaded")
    progress: Mapped[int] = mapped_column(Integer, default=5)
    message: Mapped[str] = mapped_column(String(500), default="Upload stored securely")
    error: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    result_json: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

class ResearchArtifact(Base):
    """Cached, auditable intelligence output generated from one or more source documents."""
    __tablename__ = "findoc_research_artifacts"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    artifact_uid: Mapped[str] = mapped_column(String(80), unique=True, index=True)
    module_type: Mapped[str] = mapped_column(String(80), index=True)
    document_ids_json: Mapped[list] = mapped_column(JSON)
    input_hash: Mapped[str] = mapped_column(String(80), index=True)
    payload_json: Mapped[dict] = mapped_column(JSON)
    model_version: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class WatchlistEntry(Base):
    __tablename__ = "findoc_watchlist"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_sub: Mapped[str] = mapped_column(String(255), index=True)
    document_uid: Mapped[str] = mapped_column(String(80), index=True)
    company_name: Mapped[str] = mapped_column(String(255), index=True)
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

class FinWorkspaceArtifact(Base):
    """User-scoped durable charts and analytical widgets; never executable code."""
    __tablename__ = 'findoc_fin_workspace_artifacts'
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    artifact_uid: Mapped[str] = mapped_column(String(80), unique=True, index=True)
    owner_sub: Mapped[str] = mapped_column(String(255), index=True)
    conversation_uid: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    kind: Mapped[str] = mapped_column(String(40))
    title: Mapped[str] = mapped_column(String(255))
    document_ids_json: Mapped[list] = mapped_column(JSON)
    payload_json: Mapped[dict] = mapped_column(JSON)
    pinned: Mapped[bool] = mapped_column(Boolean, default=False)
    schema_version: Mapped[int] = mapped_column(Integer, default=1)
    idempotency_key: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class MetricChoice(Base):
    """The key numbers a user chose to see on every report (MASTER RUN 4, 3.2). One row per user; owner RLS;
    optional at start-up until neon_setup.sql creates it."""
    __tablename__ = "findoc_metric_choices"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    owner_sub: Mapped[str] = mapped_column(String(255), unique=True, index=True)
    metrics_json: Mapped[list] = mapped_column(JSON, default=list)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class PinnedChart(Base):
    """A chart the user pinned to a report's dashboard (MASTER RUN 4, 3.1). Owner-scoped with forced row-level
    security; optional at start-up until neon_setup.sql creates it."""
    __tablename__ = "findoc_pinned_charts"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    owner_sub: Mapped[str] = mapped_column(String(255), index=True)
    document_uid: Mapped[str] = mapped_column(String(80), index=True)
    title: Mapped[str] = mapped_column(String(300), default="")
    spec_json: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class DocumentTableRow(Base):
    """One row of a table found in a report (MASTER RUN 4, 2.2): exact rankings, totals and growth come from these rows.

    Owner-scoped like findoc_documents (forced row-level security, findoc_app grants only). Optional at start-up:
    created by neon_setup.sql; until then the table-rows features report that setup is needed.
    """
    __tablename__ = "findoc_document_table_rows"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    owner_sub: Mapped[str] = mapped_column(String(255), index=True)
    document_uid: Mapped[str] = mapped_column(String(80), index=True)
    table_id: Mapped[str] = mapped_column(String(120), index=True)
    table_title: Mapped[str] = mapped_column(String(300), default="")
    page: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    row_index: Mapped[int] = mapped_column(Integer, default=0)
    label: Mapped[str] = mapped_column(String(300), default="")
    headers_json: Mapped[list] = mapped_column(JSON, default=list)
    cells_json: Mapped[list] = mapped_column(JSON, default=list)
    numbers_json: Mapped[dict] = mapped_column(JSON, default=dict)      # normalised numeric columns: {header: value}
    unit: Mapped[Optional[str]] = mapped_column(String(40), nullable=True)
    period: Mapped[Optional[str]] = mapped_column(String(80), nullable=True)
    source: Mapped[str] = mapped_column(String(40), default="table")       # "table" or "chart_image"
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

