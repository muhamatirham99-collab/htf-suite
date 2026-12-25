# HTTP & WebSocket API

Base URL (local): `http://localhost:8000` · OpenAPI UI: `/docs` · ReDoc: `/redoc`
· machine schema: `/openapi.json` · curated spec: [`API_SPEC.yaml`](API_SPEC.yaml).

Start the service with `htf serve --host 0.0.0.0 --port 8000` (or
`uvicorn htf_suite.api:app --port 8000`).

## Authentication, rate limiting and CORS

| Control | Environment variable | Default | Behaviour |
| --- | --- | --- | --- |
| API key | `HTF_API_KEY` | unset (disabled) | When set, every non-public HTTP request and WebSocket handshake requires `x-api-key: <value>`; otherwise `401 {"detail":"unauthorized","code":"unauthorized"}`. |
| Rate limit | `HTF_RATE_LIMIT` | `100` | Sliding 60-second window per client IP; excess requests get `429` with `Retry-After`. Set `0` to disable. |
| CORS | `HTF_CORS_ORIGINS` | `*` | Comma-separated origins. Wildcard disables credentialed CORS. |

Public paths that never require the API key: `/health`, `/docs`, `/redoc`,
`/openapi.json`, `/docs/oauth2-redirect`.

Unhandled exceptions return `500`:
`{"detail":"Internal error: …","error_id":"err_<12 hex>","code":"internal_error"}`.
Log the `error_id` when reporting a bug.

## Data loading rules

All analysis endpoints accept either:

* `"demo": true` (default) — deterministic synthetic OHLCV for `demo_rows` bars seeded by `seed` (or by grid defaults); `symbol` labels the run (`SYNTH` when omitted), or
* `"csv_path": "/abs/path/file.csv"` (or `.parquet`) — server-local file, loaded and validated through `DataLoader`; `symbol` is inferred from the filename when omitted.

Invalid files return `400` with a descriptive `detail`.

## Endpoints

### `GET /health`

```json
{"status": "ok", "version": "1.0.0", "uptime_sec": 3600}
```

### `GET /version`

```json
{
  "version": "1.0.0",
  "python": "3.12.4",
  "rust": "unavailable (Python fallback)",
  "cpp": "unavailable (Python fallback)",
  "go": "1.0.0 (source)",
  "service": "htf-suite-api"
}
```

`rust` and `cpp` report the native extension / binary version when available.

### `GET /symbols`

```json
{
  "symbols": [
    {"symbol": "BTCUSDT", "exchange": "binance", "timeframes": ["1m","5min","15min","1h","4h","1d"]},
    {"symbol": "ETHUSDT", "exchange": "binance", "timeframes": ["1m","5min","15min","1h","4h","1d"]}
  ]
}
```

The static catalogue includes BTC/ETH/SOL/BNB on Binance and BTC/ETH on Bybit.

### `POST /analyze`

Runs the full pipeline and stores the result in the run store.

**Request** (`application/json`; unknown fields are passed through as `Config`
overrides for advanced tuning):

| Field | Type | Default | Notes |
| --- | --- | --- | --- |
| `demo` | bool | `true` | Use synthetic data. |
| `demo_rows` | int | `4000` | 50 – 200,000. |
| `csv_path` | string \| null | `null` | Server-local CSV/Parquet path (takes precedence over demo). |
| `symbol` | string \| null | `null` | Label; `SYNTH` for unlabeled demo. |
| `ltf` | string | `"15min"` | Lower timeframe (`5min`, `15min`, `1h`, …). |
| `htf` | string | `"4h"` | Higher timeframe, must be greater than `ltf`. |
| `confluence` | float | `0.55` | Threshold in `[0, 1]`; long at `score >= confluence`, short at `score <= -confluence`. |
| `risk_pct` | float | `1.0` | Risk per trade as percent of equity (API-friendly unit). |
| `fee_pct` | float | `0.04` | Fee per side, percent (0.04 % = 4 bps). |
| `slippage_pct` | float | `0.02` | Slippage per side, percent (2 bps). |
| `initial_equity` | float | `10000` | Starting equity in quote currency. |
| `swing_lookback` | int | `5` | Bars on each side to confirm a swing. |
| `dealing_range_lookback` | int | `80` | Window for the dealing range. |
| `atr_period` | int | `14` | ATR lookback. |
| `stop_atr_mult` | float | `1.5` | Stop distance in ATR. |
| `target_r_mult` | float | `2.0` | Target distance in R. |
| `max_bars_in_trade` | int | `40` | Time stop. |
| `seed` | int | `42` | Synthetic data and runtime seed. |

```bash
curl -s -X POST http://localhost:8000/analyze \
  -H 'Content-Type: application/json' \
  -d '{"demo":true,"demo_rows":2000,"symbol":"BTCUSDT","ltf":"15min","htf":"4h","confluence":0.55}'
```

**Response** — JSON object:

| Key | Description |
| --- | --- |
| `run_id` | 12-hex run identifier, also used by `/runs/{run_uuid}`. |
| `status` | `"completed"`. |
| `meta` | `{version, run_id, symbol, ltf, htf, engine}`. |
| `config` | Resolved engine configuration (fractions, not API percentages). |
| `summary` | Counts: `n_bars`, `n_htf_bars`, `n_swings`, `n_signals`, `n_long_signals`, `n_short_signals`, `n_trades`, `n_structure_events`, `n_order_blocks`, `n_fvgs`, `n_liquidity_levels`, `n_sweeps`, `n_active_order_blocks`, `n_active_fvgs`. |
| `dealing_range` | `{high, low, equilibrium, position_pct, zone}` with `zone ∈ {discount, equilibrium, premium}`. |
| `stats` | `n_trades`, `n_wins`, `n_losses`, `win_rate`, `profit_factor` (null when undefined), `net_pnl`, `net_pnl_pct`, `avg_r`, `expectancy`, `avg_win`, `avg_loss`, `gross_profit`, `gross_loss`, `fees_paid`, `max_drawdown_pct`, `max_drawdown_abs`, `sharpe`, `sortino`, `calmar`, `recovery_factor`, `final_equity`, `initial_equity`, `exit_reasons`, `avg_bars_held`. |
| `signals` | `[{index, timestamp, direction, score, factors}]`; `factors` holds all nine raw values in `[-1, 1]`. |
| `trades` | `[{entry_index, exit_index, direction, entry_time, exit_time, entry_price, exit_price, stop, target, pnl, pnl_pct, r_multiple, exit_reason, bars_held, size, fees}]`. `exit_reason ∈ {target, stop, timeout, signal_flip, eod}`. |
| `candles` | Per-bar `{timestamp, open, high, low, close, volume}` for the chart (also returned for CSV inputs). |
| `structure_events` | BOS/CHoCH events with bar index, timestamp, kind, direction, broken level and strength. |
| `order_blocks` | Order-block zones with direction, top, bottom, mitigation flag and volume. |
| `fvgs` | Fair value gaps with direction, top, bottom and fill percentage. |
| `liquidity_levels` | Price, touches, first/last index, side and swept flag. |
| `sweeps` | Bar index, timestamp, level, side, wick extreme, close and reclaimed flag. |

`NaN`/`Inf` are converted to `null`; the payload is strict JSON.

### `POST /backtest`

Backtest-only view. Request fields: `csv_path`, `demo` (default `true`),
`demo_rows` (default `4000`), `symbol`, and `config` (dict of Config
overrides using engine units, e.g. `{"confluence_threshold": 0.6, "risk_per_trade": 0.005}`).

**Response keys (exactly six):** `meta`, `summary`, `stats`, `trades`,
`equity_curve` (list of floats), `equity_timestamps` (ISO-8601 strings aligned
to the curve; the curve starts at initial equity and marks open positions to
market without their entry fee, matching the native backtesters).

```bash
curl -s -X POST http://localhost:8000/backtest \
  -H 'Content-Type: application/json' \
  -d '{"demo":true,"demo_rows":1000,"config":{"confluence_threshold":0.6}}' | jq '.stats'
```

### `POST /grid`

Grid search across configuration fields.

| Field | Type | Default | Notes |
| --- | --- | --- | --- |
| `csv_path` | string \| null | — | Server-local data file. |
| `demo` | bool | `true` | Use synthetic data. |
| `demo_rows` | int | `4000` | 50 – 100,000. |
| `symbol` | string \| null | — | Label for the run. |
| `grid` | object | `{"stop_atr_mult":[1,1.5,2],"target_r_mult":[2,2.5],"confluence_threshold":[0.55,0.6]}` | Config field → list of candidate values. |
| `metric` | string | `"sharpe"` | One of `avg_r`, `calmar`, `expectancy`, `final_equity`, `max_drawdown_pct`, `net_pnl`, `net_pnl_pct`, `profit_factor`, `recovery_factor`, `sharpe`, `sortino`, `win_rate`. |
| `config` | object | `{}` | Base Config overrides applied before each combination. |
| `max_results` | int | `50` | 1 – 500 rows retained in the response. |
| `backend` | string | `"python"` | `python` or `cpp` (requires the `htf_grid` binary; otherwise a 4xx/5xx error is returned or Python fallback applies as configured). |

**Response:** `{job_id, metric, backend, n_combinations, n_completed, best, results}`.
`best` is either `null` or `{params, score, stats}`; `results` rows are
`{params, score, stats, summary}` sorted by descending score. Non-finite
scores are serialized as `null`.

### Runs

| Endpoint | Response |
| --- | --- |
| `GET /runs?symbol=&status=&limit=20` | `{runs: [{id, run_uuid, symbol, status, net_pnl, win_rate, started_at}], total}` newest first; `symbol` is case-insensitive. |
| `GET /runs/{run_uuid}` | Full stored `/analyze` payload, or `404 {"detail":"run not found"}`. |
| `DELETE /runs/{run_uuid}` | `{"deleted": true, "run_uuid": "…"}` or 404. |

When `DATABASE_URL` is configured, run history is stored in PostgreSQL and
survives API restarts. Without it, the API uses a bounded in-memory store
(default 500 runs), and rows are lost on restart.

## WebSocket `/stream`

Connect to `ws://localhost:8000/stream` (or `wss://` behind TLS).

1. **Client → server** (first message must be JSON):

```json
{"action":"subscribe","symbol":"BTCUSDT","exchange":"binance","ltf":"15min","htf":"4h","interval":2}
```

`interval` is in seconds, clamped to `0.02 … 60` (default 2 or
`HTF_STREAM_INTERVAL`). If `HTF_API_KEY` is set, include the `x-api-key`
header on the handshake.

2. **Server → client** acknowledgements and events:

```json
{"type":"subscribed","symbol":"BTCUSDT","exchange":"binance","ltf":"15min","htf":"4h"}
{"type":"candle_update","symbol":"BTCUSDT","exchange":"binance","timestamp":"2024-01-05T12:15:00Z","close":42150.5,"score":0.412,"signal":"long"}
{"type":"signal","symbol":"BTCUSDT","timestamp":"2024-01-05T12:15:00Z","direction":"long","score":0.412,"factors":{"htf_trend":1,"htf_candle":1,"range_position":0,"liquidity_sweep":0,"fvg":1,"order_block":0,"structure":1,"momentum":0,"volume":0}}
```

`signal` is sent only when the latest closed bar is a confirmed `long` or
`short`. The stream uses synthetic demo ticks in v1.0.0; it is the reference
protocol for wiring live Go-gateway candles in production.

3. **Control messages:** send `{"action":"unsubscribe"}` or
   `{"action":"close"}` to end the loop, or re-`subscribe` to reset the tick
   sequence. Errors are `{"type":"error","detail":"…"}` followed by close code
   `1008`/`1003`.

## See also

* [`web/lib/types.ts`](../web/lib/types.ts) — TypeScript contracts mirrored from this document.
* [`web/lib/ws.ts`](../web/lib/ws.ts) — browser WebSocket client.
* [`docs/tutorials/01_quickstart.md`](tutorials/01_quickstart.md) — end-to-end walkthrough.
