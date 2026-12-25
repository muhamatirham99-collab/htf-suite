-- =====================================================
-- HTF TRADING SUITE — POSTGRESQL SCHEMA
-- Version: 1.0.0
-- Requires: PostgreSQL 15+ (gen_random_uuid built in)
-- Apply with: psql "$DATABASE_URL" -f sql/schema.sql
-- =====================================================

BEGIN;

-- Runs: one row per pipeline execution
CREATE TABLE IF NOT EXISTS runs (
    id              BIGSERIAL PRIMARY KEY,
    run_uuid        UUID NOT NULL UNIQUE DEFAULT gen_random_uuid(),
    symbol          VARCHAR(64) NOT NULL,
    exchange        VARCHAR(32) NOT NULL,
    ltf             VARCHAR(16) NOT NULL,
    htf             VARCHAR(16) NOT NULL,
    config_hash     VARCHAR(64) NOT NULL,
    config_json     JSONB NOT NULL,
    started_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    finished_at     TIMESTAMPTZ,
    status          VARCHAR(16) NOT NULL DEFAULT 'running',
    -- running | completed | failed | cancelled
    error_message   TEXT,
    n_bars          INTEGER,
    n_signals       INTEGER,
    n_trades        INTEGER,
    final_equity    DOUBLE PRECISION,
    net_pnl         DOUBLE PRECISION,
    win_rate        DOUBLE PRECISION,
    profit_factor   DOUBLE PRECISION,
    max_drawdown    DOUBLE PRECISION,
    sharpe          DOUBLE PRECISION,
    sortino         DOUBLE PRECISION,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT runs_status_check CHECK (status IN ('running', 'completed', 'failed', 'cancelled'))
);

CREATE INDEX IF NOT EXISTS idx_runs_symbol ON runs(symbol, started_at DESC);
CREATE INDEX IF NOT EXISTS idx_runs_status ON runs(status);
CREATE INDEX IF NOT EXISTS idx_runs_config_hash ON runs(config_hash);

-- Trades
CREATE TABLE IF NOT EXISTS trades (
    id              BIGSERIAL PRIMARY KEY,
    run_id          BIGINT NOT NULL REFERENCES runs(id) ON DELETE CASCADE,
    entry_index     INTEGER NOT NULL,
    exit_index      INTEGER NOT NULL,
    direction       VARCHAR(8) NOT NULL CHECK (direction IN ('long', 'short')),
    entry_time      TIMESTAMPTZ NOT NULL,
    exit_time       TIMESTAMPTZ NOT NULL,
    entry_price     DOUBLE PRECISION NOT NULL,
    exit_price      DOUBLE PRECISION NOT NULL,
    stop            DOUBLE PRECISION NOT NULL,
    target          DOUBLE PRECISION NOT NULL,
    size            DOUBLE PRECISION NOT NULL,
    pnl             DOUBLE PRECISION NOT NULL,
    pnl_pct         DOUBLE PRECISION NOT NULL,
    r_multiple      DOUBLE PRECISION NOT NULL,
    exit_reason     VARCHAR(32) NOT NULL,
    bars_held       INTEGER NOT NULL,
    fees            DOUBLE PRECISION NOT NULL DEFAULT 0
);

CREATE INDEX IF NOT EXISTS idx_trades_run ON trades(run_id);
CREATE INDEX IF NOT EXISTS idx_trades_entry_time ON trades(entry_time DESC);

-- Signals
CREATE TABLE IF NOT EXISTS signals (
    id              BIGSERIAL PRIMARY KEY,
    run_id          BIGINT NOT NULL REFERENCES runs(id) ON DELETE CASCADE,
    bar_index       INTEGER NOT NULL,
    timestamp       TIMESTAMPTZ NOT NULL,
    direction       VARCHAR(8) NOT NULL CHECK (direction IN ('long', 'short')),
    score           DOUBLE PRECISION NOT NULL,
    factors         JSONB NOT NULL,
    UNIQUE (run_id, bar_index, direction)
);

CREATE INDEX IF NOT EXISTS idx_signals_run ON signals(run_id);
CREATE INDEX IF NOT EXISTS idx_signals_timestamp ON signals(timestamp DESC);

-- Structure events (BOS / CHoCH)
CREATE TABLE IF NOT EXISTS structure_events (
    id              BIGSERIAL PRIMARY KEY,
    run_id          BIGINT NOT NULL REFERENCES runs(id) ON DELETE CASCADE,
    bar_index       INTEGER NOT NULL,
    timestamp       TIMESTAMPTZ NOT NULL,
    kind            VARCHAR(8) NOT NULL CHECK (kind IN ('BOS', 'CHoCH')),
    direction       VARCHAR(8) NOT NULL CHECK (direction IN ('long', 'short')),
    broken_level    DOUBLE PRECISION NOT NULL,
    strength        DOUBLE PRECISION NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_structure_run ON structure_events(run_id);

-- Order blocks
CREATE TABLE IF NOT EXISTS order_blocks (
    id              BIGSERIAL PRIMARY KEY,
    run_id          BIGINT NOT NULL REFERENCES runs(id) ON DELETE CASCADE,
    bar_index       INTEGER NOT NULL,
    timestamp       TIMESTAMPTZ NOT NULL,
    direction       VARCHAR(8) NOT NULL CHECK (direction IN ('long', 'short')),
    top             DOUBLE PRECISION NOT NULL,
    bottom          DOUBLE PRECISION NOT NULL,
    mitigated       BOOLEAN NOT NULL DEFAULT FALSE,
    volume          DOUBLE PRECISION DEFAULT 0,
    CHECK (top >= bottom)
);

CREATE INDEX IF NOT EXISTS idx_ob_run ON order_blocks(run_id);

-- Fair value gaps
CREATE TABLE IF NOT EXISTS fvgs (
    id              BIGSERIAL PRIMARY KEY,
    run_id          BIGINT NOT NULL REFERENCES runs(id) ON DELETE CASCADE,
    bar_index       INTEGER NOT NULL,
    timestamp       TIMESTAMPTZ NOT NULL,
    direction       VARCHAR(8) NOT NULL CHECK (direction IN ('long', 'short')),
    top             DOUBLE PRECISION NOT NULL,
    bottom          DOUBLE PRECISION NOT NULL,
    filled_pct      DOUBLE PRECISION NOT NULL DEFAULT 0 CHECK (filled_pct >= 0 AND filled_pct <= 100),
    CHECK (top >= bottom)
);

CREATE INDEX IF NOT EXISTS idx_fvg_run ON fvgs(run_id);

-- Liquidity levels (swing highs/lows)
CREATE TABLE IF NOT EXISTS liquidity_levels (
    id              BIGSERIAL PRIMARY KEY,
    run_id          BIGINT NOT NULL REFERENCES runs(id) ON DELETE CASCADE,
    price           DOUBLE PRECISION NOT NULL,
    touches         INTEGER NOT NULL CHECK (touches >= 1),
    first_index     INTEGER NOT NULL,
    last_index      INTEGER NOT NULL,
    side            VARCHAR(8) NOT NULL CHECK (side IN ('buy', 'sell')),
    swept           BOOLEAN NOT NULL DEFAULT FALSE
);

CREATE INDEX IF NOT EXISTS idx_liquidity_run ON liquidity_levels(run_id);

-- Liquidity sweeps
CREATE TABLE IF NOT EXISTS sweeps (
    id              BIGSERIAL PRIMARY KEY,
    run_id          BIGINT NOT NULL REFERENCES runs(id) ON DELETE CASCADE,
    bar_index       INTEGER NOT NULL,
    timestamp       TIMESTAMPTZ NOT NULL,
    level           DOUBLE PRECISION NOT NULL,
    side            VARCHAR(8) NOT NULL CHECK (side IN ('buy', 'sell')),
    wick_extreme    DOUBLE PRECISION NOT NULL,
    close_price     DOUBLE PRECISION NOT NULL,
    reclaimed       BOOLEAN NOT NULL DEFAULT TRUE
);

CREATE INDEX IF NOT EXISTS idx_sweeps_run ON sweeps(run_id);

-- Equity curve (one row per closed bar)
CREATE TABLE IF NOT EXISTS equity_curve (
    id              BIGSERIAL PRIMARY KEY,
    run_id          BIGINT NOT NULL REFERENCES runs(id) ON DELETE CASCADE,
    bar_index       INTEGER NOT NULL,
    timestamp       TIMESTAMPTZ NOT NULL,
    equity          DOUBLE PRECISION NOT NULL,
    UNIQUE (run_id, bar_index)
);

CREATE INDEX IF NOT EXISTS idx_equity_run ON equity_curve(run_id);

-- Market data cache (hot OHLCV shared with the Go fetcher)
CREATE TABLE IF NOT EXISTS market_data (
    symbol          VARCHAR(64) NOT NULL,
    exchange        VARCHAR(32) NOT NULL,
    timeframe       VARCHAR(16) NOT NULL,
    timestamp       TIMESTAMPTZ NOT NULL,
    open            DOUBLE PRECISION NOT NULL,
    high            DOUBLE PRECISION NOT NULL,
    low             DOUBLE PRECISION NOT NULL,
    close           DOUBLE PRECISION NOT NULL,
    volume          DOUBLE PRECISION NOT NULL,
    PRIMARY KEY (symbol, exchange, timeframe, timestamp),
    CHECK (high >= low)
);

CREATE INDEX IF NOT EXISTS idx_market_data_ts ON market_data(timestamp DESC);

-- Grid search jobs
CREATE TABLE IF NOT EXISTS grid_jobs (
    id              BIGSERIAL PRIMARY KEY,
    job_uuid        UUID NOT NULL UNIQUE DEFAULT gen_random_uuid(),
    symbol          VARCHAR(64) NOT NULL,
    exchange        VARCHAR(32) NOT NULL,
    ltf             VARCHAR(16) NOT NULL,
    htf             VARCHAR(16) NOT NULL,
    grid_json       JSONB NOT NULL,
    status          VARCHAR(16) NOT NULL DEFAULT 'pending',
    -- pending | running | completed | failed
    started_at      TIMESTAMPTZ,
    finished_at     TIMESTAMPTZ,
    n_combinations  INTEGER NOT NULL,
    n_completed     INTEGER DEFAULT 0,
    best_params     JSONB,
    best_score      DOUBLE PRECISION,
    results_json    JSONB,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT grid_status_check CHECK (status IN ('pending', 'running', 'completed', 'failed'))
);

CREATE INDEX IF NOT EXISTS idx_grid_status ON grid_jobs(status);

-- Plugin registry
CREATE TABLE IF NOT EXISTS plugins (
    id              BIGSERIAL PRIMARY KEY,
    name            VARCHAR(64) NOT NULL UNIQUE,
    version         VARCHAR(32) NOT NULL,
    kind            VARCHAR(32) NOT NULL CHECK (kind IN ('indicator', 'scorer', 'backtest')),
    enabled         BOOLEAN NOT NULL DEFAULT TRUE,
    config_json     JSONB,
    registered_at   TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- Views
CREATE OR REPLACE VIEW v_run_summary AS
SELECT
    r.id,
    r.run_uuid,
    r.symbol,
    r.exchange,
    r.ltf,
    r.htf,
    r.status,
    r.n_bars,
    r.n_signals,
    r.n_trades,
    r.final_equity,
    r.net_pnl,
    r.win_rate,
    r.profit_factor,
    r.max_drawdown,
    r.sharpe,
    r.started_at,
    r.finished_at,
    EXTRACT(EPOCH FROM (r.finished_at - r.started_at)) AS duration_sec
FROM runs r
ORDER BY r.started_at DESC;

COMMIT;
