from typing import Literal
from pydantic import BaseModel, ConfigDict, Field


class SkillDefinition(BaseModel):
    model_config = ConfigDict(frozen=True, extra='forbid')
    id: str
    name: str
    description: str
    version: str
    license: str
    provenance: str
    origin: str = 'FinDoc'
    upstream_ref: str = ''
    input_schema: str = 'market-history-v1'
    intents: tuple[str, ...]
    workspaces: tuple[str, ...]
    roles: tuple[str, ...]
    tool_ids: tuple[str, ...]
    required_evidence: tuple[str, ...]
    optional_dependencies: tuple[str, ...] = ()
    output_schema: str = 'financial-skill-result-v1'


class SkillResult(BaseModel):
    model_config = ConfigDict(extra='forbid', allow_inf_nan=False)
    skill_id: str
    skill_version: str
    available: bool
    status: Literal['derived', 'unavailable', 'disabled']
    symbol: str
    currency: str | None = None
    as_of: str | None = None
    history_start: str | None = None
    input_fingerprint: str
    calculation_id: str = ''
    trace_id: str
    retrieved_at: str | None = None
    evidence: list[dict] = Field(default_factory=list)
    calculation: dict = Field(default_factory=dict)
    limitations: list[str] = Field(default_factory=list)
    # Values are validated by the canonical calculator; this envelope never rounds.
    output: dict = Field(default_factory=dict)
