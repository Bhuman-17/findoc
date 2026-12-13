from __future__ import annotations

from functools import lru_cache
import os
from pathlib import Path
from sqlalchemy.engine import URL

from pydantic import AliasChoices, Field
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[3]

# Force UTF-8 for all libpq/psycopg connections. This is important on Windows
# where the process code page can otherwise become cp1252 and reject financial
# report punctuation such as non-breaking hyphens (U+2011).
os.environ.setdefault("PGCLIENTENCODING", "UTF8")


class Settings(BaseSettings):
    """Single source of configuration for FinDoc Analyzer.

    Only values that are genuinely environment-specific are expected in `.env`.
    Stable implementation defaults stay in code so the environment file remains small.
    """

    model_config = SettingsConfigDict(
        env_file=PROJECT_ROOT / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # Application
    app_env: str = "development"
    frontend_url: str = "http://localhost:5173"
    # Backend-only cloud connections. Existing environment names are retained.
    storage_backend: str = Field(default='auto', pattern='^(auto|local|r2)$')
    r2_bucket_name: str = ''
    r2_endpoint_url: str = Field(default='', repr=False)
    r2_access_key_id: str = Field(default='', repr=False)
    r2_secret_access_key: str = Field(default='', repr=False)
    redis_enabled: bool = False
    redis_url: str = Field(default='', repr=False)
    redis_key_prefix: str = 'findoc'

    # Authentication. In local/development mode FinDoc can run without Auth0.
    # Production never silently bypasses JWT validation.
    auth_mode: str = "auto"  # auto | auth0 | local
    local_user_name: str = "Local Financial Analyst"
    local_user_email: str = "local@findoc.dev"
    local_user_role: str = "Analyst"
    auth0_domain: str = ""
    # Public SPA identifier only. Swagger never accepts a client secret.
    auth0_client_id: str = Field(default='', validation_alias=AliasChoices('AUTH0_CLIENT_ID', 'VITE_AUTH0_CLIENT_ID', 'auth0_client_id'))
    api_audience: str = ""
    algorithms: str = "RS256"
    auth0_role_namespace: str = "https://stateful-agent.com"

    # Langfuse: Prompt Management + Observability + Evaluation
    langfuse_secret_key: str = ""
    langfuse_public_key: str = ""
    langfuse_base_url: str = Field(
        default="https://cloud.langfuse.com",
        validation_alias=AliasChoices("LANGFUSE_BASE_URL", "LANGFUSE_HOST"),
    )

    # PostgreSQL + pgvector
    db_user: str = "postgres"
    db_password: str = ""
    db_host: str = "localhost"
    db_port: int = 9000
    db_name: str = "findoc_db"
    vector_table: str = Field(default="findoc_vectors", validation_alias="DB_TABLE_NAME")
    embed_dim: int = 1536

    # Provider selection retains Azure compatibility; existing vectors stay 1536-dimensional.
    llm_provider: str = Field(default="azure", pattern="^(azure|openai)$")
    openai_api_key: str = Field(default="", repr=False)
    # gpt-5-mini was shut down by OpenAI on 11 Dec 2026; gpt-5.4-mini replaces it (v1.4.2).
    openai_llm_model: str = "gpt-5.4-mini"
    openai_embedding_model: str = "text-embedding-3-small"
    health_llm_probe_enabled: bool = False
    markets_model_explanations_enabled: bool = True

    @property
    def llm_model(self) -> str:
        return self.openai_llm_model if self.llm_provider == "openai" else self.azure_openai_llm_deployment

    @property
    def embedding_model(self) -> str:
        return self.openai_embedding_model if self.llm_provider == "openai" else self.azure_openai_embedding_deployment

    @property
    def model_configured(self) -> bool:
        return bool(self.openai_api_key) if self.llm_provider == "openai" else bool(self.azure_openai_api_key and self.azure_openai_endpoint)

    @property
    def model_endpoint(self) -> str:
        return "https://api.openai.com/v1" if self.llm_provider == "openai" else self.azure_openai_endpoint

    @property
    def provider_version(self) -> str:
        return "v1" if self.llm_provider == "openai" else self.azure_openai_api_version

    # Optional Azure compatibility settings; not required in OpenAI mode.
    azure_openai_endpoint: str = ""
    azure_openai_api_key: str = ""
    azure_openai_llm_deployment: str = "gpt-5.4-mini"
    azure_openai_embedding_deployment: str = "text-embedding-3-small"
    azure_openai_api_version: str = "2024-02-01"
    performance_streaming_measurement: bool = False  # Optional backend TTFT diagnostic; no model change.
    # Interactive Ask FinDoc latency. Applies only to user-facing answer/rewrite
    # calls (same GPT-5.4-mini deployment); Board agents already use "low".
    # OpenAI mode sends "low" (model_provider.normalize_chat_options), "none" on tool calls; gpt-5.4-mini accepts
    # none/low/medium/high/xhigh, and a rejected "minimal" (Azure mode only) retries once with "low".
    # Empty string = model default effort.
    chat_reasoning_effort: str = Field(default="low", pattern="^(|minimal|low|medium|high)$")
    # Stream redacted draft text to /query/stream while the answer is generated.
    # The verified final answer always replaces the draft.
    chat_draft_streaming: bool = True
    # inline: judge blocks the response (legacy) | background: score after the
    # response is sent | off. Judge scores do not drive escalation (HandoffService).
    live_judge_mode: str = Field(default="off", pattern="^(inline|background|off)$")
    # Manager agent for open Smart Context questions (plans tools, runs them in
    # parallel, composes a cited answer). Needs Azure OpenAI; off = legacy router only.
    chat_agent_enabled: bool = True
    chat_agent_max_tools: int = Field(default=4, ge=1, le=6)
    chat_agent_tool_timeout_s: float = Field(default=25.0, gt=0, le=60)
    # The planner only emits a short JSON plan; "minimal" falls back to "low" if rejected.
    chat_agent_planner_effort: str = Field(default="minimal", pattern="^(|minimal|low|medium|high)$")
    # Small-instance limits (Render Starter, 512 MB). 0 = unlimited (local development default);
    # the Docker image sets DB pool 3+2, 4 concurrent chats and 1 ingestion at a time.
    db_pool_size: int = Field(default=12, ge=1, le=50)
    db_max_overflow: int = Field(default=18, ge=0, le=50)
    max_concurrent_chats: int = Field(default=0, ge=0, le=64)
    chat_busy_wait_s: float = Field(default=20.0, ge=0, le=120)
    max_concurrent_ingestions: int = Field(default=0, ge=0, le=8)
    # Ingestion memory (512 MB plan): embeddings + pgvector inserts in batches; documents above the page limit are
    # refused politely when they arrive, before any job or parsing (0 = no limit). 150 pages / 25 MB keeps one
    # ingestion well inside the 512 MB plan (local probe 13 Nov; see docs/09_Deployment_and_Operations.md).
    vector_batch_size: int = Field(default=64, ge=8, le=512)
    max_ingest_pages: int = Field(default=150, ge=0, le=5000)
    max_upload_mb: int = Field(default=25, ge=1, le=200)
    # One heavy job at a time (report reading, Board, Compare, Portfolio): app/services/heavy_queue.py.
    max_heavy_jobs: int = Field(default=1, ge=1, le=8)
    # Cost ledger (app/services/cost_ledger.py). Prices default to the OpenAI gpt-5.4-mini list price
    # (USD per 1M tokens: input 0.75, output 4.50; developers.openai.com/api/docs/models/gpt-5.4-mini, Dec 2026);
    # check them against the invoice. USD_INR_RATE=0 uses the live FX rate.
    llm_input_usd_per_1m: float = Field(default=0.75, ge=0)
    llm_output_usd_per_1m: float = Field(default=4.50, ge=0)
    usd_inr_rate: float = Field(default=0.0, ge=0)
    daily_token_budget: int = Field(default=0, ge=0)
    # Composer over retrieved evidence: every number is then checked by the deterministic critic, so the
    # writer needs little reasoning. "minimal" cut mixed-1 time to first text from ~11 s to ~4 s (2026-11-12).
    chat_agent_composer_effort: str = Field(default="minimal", pattern="^(|minimal|low|medium|high)$")
    # 2.7 (F02): conversational / concept answers need no reasoning; "low" took 13.7 s on a follow-up example.
    chat_general_effort: str = Field(default="minimal", pattern="^(|minimal|low|medium|high)$")
    # Critic agent: one revision call only when the deterministic review finds a problem.
    chat_critic_revise: bool = True
    chat_critic_revise_budget_s: float = Field(default=11.0, ge=0, le=120)   # skip the rewrite if research took longer
    # Per-user request budgets per minute (0 disables a bucket); see app/core/rate_limit.py.
    rate_limit_enabled: bool = True
    rate_limit_chat_per_minute: int = Field(default=20, ge=0, le=1000)
    rate_limit_upload_per_minute: int = Field(default=10, ge=0, le=1000)
    rate_limit_board_per_minute: int = Field(default=6, ge=0, le=1000)
    rate_limit_voice_per_minute: int = Field(default=30, ge=0, le=1000)
    # Shared (Redis) cap on open web searches across all users and API processes.
    open_web_searches_per_minute: int = Field(default=30, ge=1, le=600)
    # Local per-process, per-provider discovery quota (Exa/Tavily). Default unchanged (5).
    provider_requests_per_minute: int = Field(default=5, ge=1, le=600)

    # LlamaParse multimodal parsing
    llama_cloud_api_key: str = ""
    read_chart_images: bool = True        # 2.1: read chart images in PDFs with the vision model at upload

    # MCP
    mcp_server_url: str = "http://127.0.0.1:8010"
    mcp_enabled: bool = True
    hf_token: str = ""
    hf_mcp_url: str = "https://huggingface.co/mcp"
    # Existing SQL BoardRun rows form the external worker's durable queue.
    board_execution_mode: str = "inprocess"  # inprocess | external
    board_worker_namespace: str = "findoc-local"
    board_research_report_enabled: bool = True  # Additive delivery/status upgrade; false restores legacy presentation/status.
    # Board v2 (release 12): deterministic plan, parallel waves, 12 agents, memo. BOARD_V2=0 starts new market-mode runs
    # on the v1 engine again (rollback); runs keep the engine they were created with.
    board_v2: bool = True
    financial_intelligence_enabled: bool = True
    financial_skills_enabled: bool = True
    tavily_api_key: str = ""  # Optional; absence returns an explicit unavailable search observation.
    exa_api_key: str = Field(default="",repr=False)
    web_research_provider: str = Field(default='tavily',pattern='^(tavily|exa|hybrid)$')
    # Optional research providers; store secrets only in the backend .env.
    twelve_data_api_key: str = ""
    simfin_api_key: str = ""
    simfin_enabled: bool = False
    simfin_bulk_downloads_allowed: bool = False  # explicit account/licence confirmation required
    # Provider choice applies only to the investment market history adapter.
    market_data_provider: str = "twelvedata"  # twelvedata | alphavantage
    alpha_vantage_api_key: str = Field(default="", validation_alias=AliasChoices("ALPHA_VANTAGE_API_KEY", "MARKET_DATA_API_KEY", "alpha_vantage_api_key"))
    sec_user_agent: str = ""

    # ElevenLabs voice layer. Credentials are backend-only; the browser receives
    # short-lived Scribe tokens / signed conversation URLs, never the API key.
    elevenlabs_enabled: bool = False
    elevenlabs_api_key: str = ""
    elevenlabs_voice_id: str = ""
    elevenlabs_agent_id: str = ""
    elevenlabs_tts_model: str = "eleven_multilingual_v2"
    elevenlabs_tts_output_format: str = "mp3_44100_128"
    elevenlabs_stt_model: str = "scribe_v2_realtime"
    elevenlabs_auto_speak: bool = False

    # Evaluation SLOs
    # Evaluation thresholds are intentionally pragmatic. FinDoc records the raw
    # scores, but soft LLM-judge variance should not push almost every answer to
    # human review. Hard failures (no evidence, unsupported math, missing citations)
    # still escalate independently in HandoffService.
    slo_routing_accuracy: float = 0.80
    slo_retrieval_hit5: float = 0.75
    slo_numerical_correctness: float = 0.95
    slo_faithfulness: float = 0.55
    slo_answer_relevance: float = 0.50
    slo_citation_completeness: float = 0.65

    # Retrieval / large-document tuning
    warmup_retrieval_max_chunks: int = 5000
    warmup_delay_s: float = 20.0
    retrieval_candidate_k: int = 24
    retrieval_answer_top_k: int = 6        # 2b: composer passages (was 8)
    # v1.2 fix 6 (controlled try): composer passages for a simple single-fact question; 0 = off (use answer_top_k).
    # Kept only if the judge-50 run holds recall >= 0.75 and faithfulness >= 0.80.
    retrieval_simple_fact_top_k: int = 3
    # Off by default: a blocking GPT call for a bounded +0.035 score nudge. The
    # frozen offline evaluation already runs without it (no model calls).
    retrieval_llm_rerank: bool = False
    retrieval_rerank_pool: int = 14
    retrieval_min_relative_score: float = 0.97   # 2b: passages below this share of the best score are not sent to the composer
    capstone_rules_top_k: int = 0             # 2c: extra retrieved passages when the capstone attaches its four rule pages
    retrieval_dedupe_similarity: float = 0.9     # 2b: near-duplicate passages (word overlap) are sent once
    retrieval_bm25_weight: float = 1.0      # 2.5: RRF weights of the lexical and dense lists
    retrieval_vector_weight: float = 1.05
    retrieval_rerank_timeout_s: float = 6.0     # 2.3: past this, keep the hybrid order (research p95 <= 25 s)
    retrieval_neighbor_window: int = 1
    retrieval_max_context_chars: int = 22000

    # Structured extraction map-reduce tuning. Large reports are processed in
    # bounded page batches instead of truncating the document after ~70k chars.
    structured_batch_pages: int = 10
    structured_batch_chars: int = 36000

    # Human handoff
    handoff_confidence_threshold: float = 0.18
    handoff_email_enabled: bool = False
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_username: str = ""
    smtp_password: str = ""
    application_email: str = ""
    support_email: str = ""

    # Admin / UX
    admin_roles: str = "Admin"
    news_ticker_enabled: bool = True
    news_ticker_symbols: str = "^BSESN,^NSEI,^GSPC,GC=F"

    @property
    def auth0_algorithms(self) -> list[str]:
        return [x.strip() for x in self.algorithms.split(",") if x.strip()]

    @property
    def auth0_roles_claim(self) -> str:
        return f"{self.auth0_role_namespace.rstrip('/')}/roles"

    @property
    def sqlalchemy_url(self) -> URL:
        """Build a SQLAlchemy URL without corrupting usernames that contain spaces.

        Using urllib.parse.quote_plus turns a space into ``+``. SQLAlchemy/psycopg can
        then interpret that literally as part of the PostgreSQL role name. ``URL.create``
        preserves credentials safely and correctly handles spaces and special characters.
        """
        return URL.create(
            drivername="postgresql+psycopg",
            username=self.db_user,
            password=self.db_password,
            host=self.db_host,
            port=self.db_port,
            database=self.db_name,
            query={"client_encoding": "utf8"},
        )


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
