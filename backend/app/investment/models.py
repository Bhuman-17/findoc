"""Additive, owner-scoped board persistence. No financial source tables are changed."""
from datetime import datetime
from sqlalchemy import String, Integer, JSON, Text, Boolean, DateTime, Float, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column
from app.db.base import Base

class BoardRun(Base):
    __tablename__ = 'findoc_board_runs'
    run_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    owner_sub: Mapped[str] = mapped_column(String(255), index=True)
    status: Mapped[str] = mapped_column(String(30), default='queued', index=True)
    request_json: Mapped[dict] = mapped_column(JSON)
    state_json: Mapped[dict] = mapped_column(JSON, default=dict)
    saved: Mapped[bool] = mapped_column(Boolean, default=False)
    pause_requested: Mapped[bool] = mapped_column(Boolean, default=False)
    lease: Mapped[str | None] = mapped_column(String(64), nullable=True)
    heartbeat: Mapped[float] = mapped_column(Float, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

class BoardEvent(Base):
    __tablename__ = 'findoc_board_events'
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    run_id: Mapped[str] = mapped_column(String(64), index=True)
    owner_sub: Mapped[str] = mapped_column(String(255), index=True)
    node: Mapped[str] = mapped_column(String(60))
    stage: Mapped[str] = mapped_column(String(40))
    detail: Mapped[dict] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

class BoardToolCall(Base):
    __tablename__ = 'findoc_board_tools'
    __table_args__ = (UniqueConstraint('run_id','cache_key'),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    run_id: Mapped[str] = mapped_column(String(64), index=True)
    owner_sub: Mapped[str] = mapped_column(String(255), index=True)
    cache_key: Mapped[str] = mapped_column(String(64))
    tool: Mapped[str] = mapped_column(String(80))
    arguments: Mapped[dict] = mapped_column(JSON)
    observation: Mapped[dict] = mapped_column(JSON)
    elapsed_ms: Mapped[float] = mapped_column(Float)

class BoardCheckpoint(Base):
    __tablename__ = 'findoc_board_checkpoints'
    __table_args__ = (UniqueConstraint('run_id','namespace','checkpoint_id'),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    run_id: Mapped[str] = mapped_column(String(64), index=True)
    owner_sub: Mapped[str] = mapped_column(String(255), index=True)
    namespace: Mapped[str] = mapped_column(String(300), default='')
    checkpoint_id: Mapped[str] = mapped_column(String(80))
    parent_id: Mapped[str | None] = mapped_column(String(80), nullable=True)
    checkpoint: Mapped[dict] = mapped_column(JSON)
    meta: Mapped[dict] = mapped_column(JSON)
    writes: Mapped[dict] = mapped_column(JSON, default=dict)
