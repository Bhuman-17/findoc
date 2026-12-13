-- Additive migration: no business rows, owners or passwords are changed.
BEGIN;
CREATE TABLE IF NOT EXISTS findoc_user_memory (
	id SERIAL NOT NULL,
	owner_sub VARCHAR(255) NOT NULL,
	kind VARCHAR(16) NOT NULL,
	key VARCHAR(80) NOT NULL,
	value TEXT NOT NULL,
	source_conversation_uid VARCHAR(64),
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
	PRIMARY KEY (id),
	CONSTRAINT uq_findoc_user_memory_owner_kind_key UNIQUE (owner_sub, kind, key)
);
CREATE INDEX IF NOT EXISTS ix_findoc_user_memory_owner_sub ON findoc_user_memory (owner_sub);
ALTER TABLE "public"."findoc_user_memory" ENABLE ROW LEVEL SECURITY;
ALTER TABLE "public"."findoc_user_memory" FORCE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS findoc_fence ON "public"."findoc_user_memory";
DROP POLICY IF EXISTS findoc_read ON "public"."findoc_user_memory";
DROP POLICY IF EXISTS findoc_write ON "public"."findoc_user_memory";
CREATE POLICY findoc_fence ON "public"."findoc_user_memory" AS RESTRICTIVE USING (FALSE OR (owner_sub=NULLIF(current_setting('findoc.subject',true),''))) WITH CHECK (FALSE OR (owner_sub=NULLIF(current_setting('findoc.subject',true),'')));
CREATE POLICY findoc_read ON "public"."findoc_user_memory" FOR SELECT USING (FALSE OR (owner_sub=NULLIF(current_setting('findoc.subject',true),'')));
CREATE POLICY findoc_write ON "public"."findoc_user_memory" FOR ALL USING (FALSE OR (owner_sub=NULLIF(current_setting('findoc.subject',true),''))) WITH CHECK (FALSE OR (owner_sub=NULLIF(current_setting('findoc.subject',true),'')));
GRANT SELECT, INSERT, UPDATE, DELETE ON public.findoc_user_memory TO findoc_app;
GRANT USAGE, SELECT ON SEQUENCE public.findoc_user_memory_id_seq TO findoc_app;
COMMIT;
