-- =====================================================
-- Sample seed data for local development
-- Load after schema.sql and migrations:
--   psql "$DATABASE_URL" -f sql/schema.sql
--   psql "$DATABASE_URL" -f sql/migrations/002_add_run_metadata.sql
--   psql "$DATABASE_URL" -f sql/seeds/sample.sql
-- Mirrors the deterministic 4,000-bar demo run (seed 42).
-- =====================================================

BEGIN;

INSERT INTO runs (
    run_uuid, symbol, exchange, ltf, htf, config_hash, config_json,
    started_at, finished_at, status, n_bars, n_signals, n_trades,
    final_equity, net_pnl, win_rate, profit_factor, max_drawdown, sharpe, sortino, engine, tags
) VALUES (
    '11111111-1111-4111-8111-111111111111', 'BTCUSDT', 'binance', '15min', '4h',
    'demo-seed-42', '{"confluence_threshold": 0.55, "htf": "4h", "ltf": "15min", "demo": true}'::jsonb,
    NOW() - INTERVAL '2 minutes', NOW(), 'completed', 4000, 250, 128,
    19039.806504, 9039.806504, 0.578125, 2.105072, -7.825606, 13.723624, 20.196888,
    'python', ARRAY['demo', 'v1.0.0']
)
ON CONFLICT (run_uuid) DO NOTHING;

INSERT INTO signals (run_id, bar_index, timestamp, direction, score, factors)
SELECT r.id, 3999, NOW() - INTERVAL '1 minute', 'long', 0.72,
       '{"htf_trend": 1, "htf_candle": 1, "range_position": 1, "liquidity_sweep": 0, "fvg": 1, "order_block": 0, "structure": 1, "momentum": -1, "volume": 0}'::jsonb
FROM runs r
WHERE r.run_uuid = '11111111-1111-4111-8111-111111111111'
ON CONFLICT (run_id, bar_index, direction) DO NOTHING;

INSERT INTO trades (
    run_id, entry_index, exit_index, direction, entry_time, exit_time,
    entry_price, exit_price, stop, target, size, pnl, pnl_pct, r_multiple, exit_reason, bars_held, fees
)
SELECT r.id, 120, 132, 'long', NOW() - INTERVAL '3 hours', NOW() - INTERVAL '2 hours',
       125.10, 127.40, 124.60, 127.40, 1.0, 2.30, 0.0184, 4.6, 'target', 12, 0.10
FROM runs r
WHERE r.run_uuid = '11111111-1111-4111-8111-111111111111'
  AND NOT EXISTS (SELECT 1 FROM trades t WHERE t.run_id = r.id AND t.entry_index = 120);

INSERT INTO grid_jobs (
    job_uuid, symbol, exchange, ltf, htf, grid_json, status,
    started_at, finished_at, n_combinations, n_completed, best_params, best_score, backend
) VALUES (
    '22222222-2222-4222-8222-222222222222', 'BTCUSDT', 'binance', '15min', '4h',
    '{"confluence_threshold": [0.5, 0.55, 0.6, 0.65], "cooldown_bars": [2, 4, 6]}'::jsonb,
    'completed', NOW() - INTERVAL '10 minutes', NOW() - INTERVAL '9 minutes',
    12, 12, '{"confluence_threshold": 0.55, "cooldown_bars": 4}'::jsonb, 13.72, 'python'
)
ON CONFLICT (job_uuid) DO NOTHING;

COMMIT;
