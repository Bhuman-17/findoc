-- Additive Investment Board persistence. Existing financial/user tables are untouched.

BEGIN;


CREATE TABLE IF NOT EXISTS findoc_board_runs (
	run_id VARCHAR(64) NOT NULL, 
	owner_sub VARCHAR(255) NOT NULL, 
	status VARCHAR(30) NOT NULL, 
	request_json JSON NOT NULL, 
	state_json JSON NOT NULL, 
	saved BOOLEAN NOT NULL, 
	pause_requested BOOLEAN NOT NULL, 
	lease VARCHAR(64), 
	heartbeat FLOAT NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	PRIMARY KEY (run_id)
)

;

CREATE INDEX IF NOT EXISTS ix_findoc_board_runs_status ON findoc_board_runs (status);

CREATE INDEX IF NOT EXISTS ix_findoc_board_runs_owner_sub ON findoc_board_runs (owner_sub);


CREATE TABLE IF NOT EXISTS findoc_board_events (
	id SERIAL NOT NULL, 
	run_id VARCHAR(64) NOT NULL, 
	owner_sub VARCHAR(255) NOT NULL, 
	node VARCHAR(60) NOT NULL, 
	stage VARCHAR(40) NOT NULL, 
	detail JSON NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	PRIMARY KEY (id)
)

;

CREATE INDEX IF NOT EXISTS ix_findoc_board_events_run_id ON findoc_board_events (run_id);

CREATE INDEX IF NOT EXISTS ix_findoc_board_events_owner_sub ON findoc_board_events (owner_sub);


CREATE TABLE IF NOT EXISTS findoc_board_tools (
	id SERIAL NOT NULL, 
	run_id VARCHAR(64) NOT NULL, 
	owner_sub VARCHAR(255) NOT NULL, 
	cache_key VARCHAR(64) NOT NULL, 
	tool VARCHAR(80) NOT NULL, 
	arguments JSON NOT NULL, 
	observation JSON NOT NULL, 
	elapsed_ms FLOAT NOT NULL, 
	PRIMARY KEY (id), 
	UNIQUE (run_id, cache_key)
)

;

CREATE INDEX IF NOT EXISTS ix_findoc_board_tools_run_id ON findoc_board_tools (run_id);

CREATE INDEX IF NOT EXISTS ix_findoc_board_tools_owner_sub ON findoc_board_tools (owner_sub);


CREATE TABLE IF NOT EXISTS findoc_board_checkpoints (
	id SERIAL NOT NULL, 
	run_id VARCHAR(64) NOT NULL, 
	owner_sub VARCHAR(255) NOT NULL, 
	namespace VARCHAR(300) NOT NULL, 
	checkpoint_id VARCHAR(80) NOT NULL, 
	parent_id VARCHAR(80), 
	checkpoint JSON NOT NULL, 
	meta JSON NOT NULL, 
	writes JSON NOT NULL, 
	PRIMARY KEY (id), 
	UNIQUE (run_id, namespace, checkpoint_id)
)

;

CREATE INDEX IF NOT EXISTS ix_findoc_board_checkpoints_run_id ON findoc_board_checkpoints (run_id);

CREATE INDEX IF NOT EXISTS ix_findoc_board_checkpoints_owner_sub ON findoc_board_checkpoints (owner_sub);

COMMIT;