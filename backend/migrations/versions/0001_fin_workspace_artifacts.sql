-- FinDoc Enterprise v6.5: additive, non-destructive financial widget persistence.
-- Apply only after backing up an existing PostgreSQL database.
-- The normal application bootstrap also creates this table through SQLAlchemy metadata.
BEGIN;
CREATE TABLE IF NOT EXISTS findoc_fin_workspace_artifacts (
    id SERIAL PRIMARY KEY,
    artifact_uid VARCHAR(80) NOT NULL UNIQUE,
    owner_sub VARCHAR(255) NOT NULL,
    kind VARCHAR(40) NOT NULL,
    title VARCHAR(255) NOT NULL,
    document_ids_json JSON NOT NULL,
    payload_json JSON NOT NULL,
    pinned BOOLEAN NOT NULL DEFAULT FALSE,
    conversation_uid VARCHAR(64),
    schema_version INTEGER NOT NULL DEFAULT 1,
    idempotency_key VARCHAR(100),
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS ix_findoc_fin_workspace_artifacts_owner_sub ON findoc_fin_workspace_artifacts(owner_sub);
CREATE INDEX IF NOT EXISTS ix_findoc_fin_workspace_artifacts_artifact_uid ON findoc_fin_workspace_artifacts(artifact_uid);
CREATE INDEX IF NOT EXISTS ix_findoc_fin_workspace_artifacts_conversation_uid ON findoc_fin_workspace_artifacts(conversation_uid);
COMMIT;
