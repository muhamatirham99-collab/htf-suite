-- 002_add_run_metadata.sql
-- Adds run provenance columns (engine/backend, tags, notes) and a helper
-- index for looking up grid jobs by backend. Safe to re-run.

BEGIN;

ALTER TABLE runs ADD COLUMN IF NOT EXISTS engine VARCHAR(16) NOT NULL DEFAULT 'python';
ALTER TABLE runs ADD COLUMN IF NOT EXISTS tags TEXT[] NOT NULL DEFAULT '{}';
ALTER TABLE runs ADD COLUMN IF NOT EXISTS notes TEXT;

ALTER TABLE runs DROP CONSTRAINT IF EXISTS runs_engine_check;
ALTER TABLE runs ADD CONSTRAINT runs_engine_check
    CHECK (engine IN ('auto', 'python', 'rust', 'cpp', 'go'));

CREATE INDEX IF NOT EXISTS idx_runs_tags ON runs USING GIN (tags);

ALTER TABLE grid_jobs ADD COLUMN IF NOT EXISTS backend VARCHAR(16) NOT NULL DEFAULT 'python';
ALTER TABLE grid_jobs DROP CONSTRAINT IF EXISTS grid_backend_check;
ALTER TABLE grid_jobs ADD CONSTRAINT grid_backend_check
    CHECK (backend IN ('python', 'cpp'));

CREATE INDEX IF NOT EXISTS idx_grid_backend ON grid_jobs(backend, created_at DESC);

-- Per-signal latest helper: the most recent confirmed signals across runs.
CREATE OR REPLACE VIEW v_latest_signals AS
SELECT DISTINCT ON (s.run_id)
    s.run_id,
    s.bar_index,
    s.timestamp,
    s.direction,
    s.score,
    s.factors
FROM signals s
ORDER BY s.run_id, s.timestamp DESC, s.id DESC;

-- Trade ledger joined with run context for reporting.
CREATE OR REPLACE VIEW v_trade_ledger AS
SELECT
    r.run_uuid,
    r.symbol,
    r.exchange,
    r.ltf,
    r.htf,
    t.entry_index,
    t.exit_index,
    t.direction,
    t.entry_time,
    t.exit_time,
    t.entry_price,
    t.exit_price,
    t.stop,
    t.target,
    t.size,
    t.pnl,
    t.pnl_pct,
    t.r_multiple,
    t.exit_reason,
    t.bars_held,
    t.fees
FROM trades t
JOIN runs r ON r.id = t.run_id;

COMMIT;
