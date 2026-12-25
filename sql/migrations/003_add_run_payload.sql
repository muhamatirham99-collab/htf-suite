-- Store the complete API payload for durable run lookup and deletion.
-- Safe to re-run.

BEGIN;

ALTER TABLE runs ADD COLUMN IF NOT EXISTS payload_json JSONB;

CREATE INDEX IF NOT EXISTS idx_runs_payload_run_id
    ON runs ((payload_json->>'run_id'));

COMMIT;
