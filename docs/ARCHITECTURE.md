# Architecture

HTF Trading Suite is a polyglot monorepo with one semantic source of truth:
the Python engine in `python/htf_suite/`. Every other component either feeds
data into it, accelerates it, exposes it, or persists its outputs.

![Architecture diagram](assets/architecture.svg)

## 1. Data flow

```text
Exchange REST ──► Go gateway ──► (Redis cache, optional) ──► HTTP JSON
CSV / Parquet ─────────────────────────────────────────────► DataLoader
Synthetic demo (seed) ─────────────────────────────────────► DataLoader
                                                               │
                                                               ▼
                         ┌──────────────────────────────────────────┐
                         │            Python core engine            │
                         │  validate → HTF merge → swings → structure│
                         │  → order blocks → FVG → liquidity/sweeps  │
                         │  → dealing range → 9-factor score         │
                         │  → signals → ATR backtest → metrics       │
                         └──────────────┬───────────────────────────┘
                                        │
             ┌──────────────────────────┼───────────────────────────┐
             ▼                          ▼                           ▼
      CLI + exports              FastAPI + WS                 Rust htf_native
   (JSON/CSV/PNG/ZIP)         runs store, grid           (optional accelerators)
                                        │
                                        ▼
                               Next.js dashboard
```

## 2. Python core (`python/htf_suite/`)

| Module | Responsibility |
| --- | --- |
| `config.py` | `Config` dataclass, timeframe parsing, YAML/JSON loading, factor weights, validation. |
| `data.py` | `DataLoader` for CSV, Parquet and deterministic synthetic OHLCV; normalisation and validation. |
| `utils.py` | Timeframe helpers, safe JSON conversion, deterministic seeding, atomic I/O. |
| `htf.py` | Higher-timeframe resampling and the `available_at` causality-preserving merge. |
| `swings.py` | Fractal swing highs/lows confirmed only after `lookback` bars. |
| `structure.py` | BOS / CHoCH classification, broken levels and strength. |
| `order_blocks.py` | Order-block detection around breaks, mitigation tracking, age limits. |
| `fvg.py` | Three-candle fair value gaps, minimum-size filter, fill percentage. |
| `liquidity.py` | Equal-high/low liquidity pools and wick sweeps with reclaim logic. |
| `premium_discount.py` | Dealing range, equilibrium, position percentage and zone. |
| `confluence.py` | Nine signed factors, weighted aggregation, long/short signal thresholds. |
| `signals.py` | Signal extraction with `index`, `timestamp`, `direction`, `score`, `factors`. |
| `backtest.py` | Event-driven bar-by-bar simulator (stops, targets, fees, slippage, exits). |
| `metrics.py` | Trade and equity statistics: win rate, PF, expectancy, Sharpe, Sortino, Calmar, drawdown. |
| `pipeline.py` | `run_pipeline`, `build_payload`, orchestration and run metadata. |
| `exporter.py` | JSON report, CSV exports, BibTeX, README, ZIP bundle. |
| `viz.py` | Matplotlib candlestick chart with structure overlays, factors and equity. |
| `grid.py` | Cartesian parameter grid, ranking, optional C++ backend delegation. |
| `native.py` | Optional `htf_native` import / C++ binary discovery with graceful fallback. |
| `plugins/` | Plugin protocol and entry-point registry for indicators, scorers and backtest hooks. |
| `api.py` | FastAPI app, Pydantic request models, run store, middleware, WebSocket stream. |
| `cli.py` | Click groups: `analyze`, `grid`, `serve`, `fetch`, `plugins`, `version`. |

### 2.1 Pipeline stages

1. **Input** — `DataLoader` returns a validated `DatetimeIndex`/UTC OHLCV frame
   with sorted timestamps and no duplicate bars. Synthetic data is generated
   deterministically from `seed`.
2. **HTF merge** — LTF data is resampled to the HTF interval; each HTF candle
   gets `available_at = bucket_open + htf_interval`; LTF bars are joined with
   `merge_asof` on `available_at` (see `ANTI_REPAINT.md`).
3. **Structure** — swings, BOS/CHoCH, order blocks, FVGs, liquidity pools,
   sweeps and the current dealing range are computed strictly left-to-right.
4. **Scoring** — each of the nine factors returns `-1`, `0` or `+1` (or a
   fractional value for the volume factor). The weighted sum is normalised to
   `[-1, +1]`.
5. **Signals** — `score >= confluence_threshold` → long; `score <= -threshold`
   → short. Signals are emitted at bar close.
6. **Backtest** — signals fill at the next bar's open (or next available open
   after a gap), with ATR stop/target, `max_bars_in_trade` timeout, signal-flip
   exits and end-of-data closure. Entry costs are charged on entry and exit
   costs on exit; mark-to-market curves exclude the entry fee until the trade
   closes, matching the native implementations.
7. **Reporting** — `build_payload` returns strictly JSON-safe structures
   (`NaN`/`Inf` → `null`); `exporter` writes the bundle.

### 2.2 Backtest fill semantics (shared contract)

The Python, Rust and C++ backtesters implement the same priority order on
every bar after entry:

1. **Timeout** at bar `j == entry + max_bars_in_trade` (exit at close).
2. **Signal flip** — opposing signal at bar `j` closes at next bar's open.
3. **Stop before target** within the same bar; if the bar opens beyond the
   stop/target (gap), fill at the open instead.
4. **End of data** — any open position closes at the last bar's close.

Fees apply to both legs (`fee_pct` per side); slippage moves fills against the
position (`slippage_pct`). Position size is `risk_per_trade * equity / stop_distance`.

## 3. Native components

### Rust — `rust/` (Apache-2.0)

* `utils.rs` — validation, percent helpers, finite checks.
* `indicators.rs` — `detect_swings`, `detect_fvg`, `ema`, `atr`.
* `backtest.rs` — pure Rust backtester + `BacktestOutput`, `Trade` and unit tests.
* `lib.rs` — PyO3 module `htf_native` exposing functions and `__version__`.
* `benches/benchmarks.rs` — timing harness at 10k / 100k / 1M bars.

The Python engine uses `native.py` to detect `htf_native`; score/backtest
results still flow through Python orchestrations so feature flags remain
consistent.

### C++ — `cpp/` (Apache-2.0)

`htf_core` (static) implements indicators, backtester, config merging and
statistics; `htf_grid` (executable) reads a JSON job from stdin and emits
ranked results. OpenMP parallelises the grid loop when available. `ctest`
runs deterministic unit tests on the indicator, backtest and JSON layers.

### Go — `go/` (Apache-2.0)

The gateway wraps Binance and Bybit public REST APIs with:

* timeframe mapping and backwards pagination,
* a bounded retry loop with exponential backoff (retries network errors,
  HTTP 429 and 5xx; fails fast on 400),
* optional RESP2 Redis `GET`/`SET ... PX` cache keyed by
  `htf:ohlcv:<exchange>:<symbol>:<timeframe>:<limit>`,
* REST (`/health`, `/ohlcv`, `/symbols`, `/stream`) and optional one-shot fetch.

## 4. Web dashboard (`web/`)

* `app/page.tsx` — client dashboard: settings state, initial demo run, chart,
  stat cards, score panel and ledger.
* `app/api/proxy/[...path]/route.ts` — server-side proxy to FastAPI, injecting
  `HTF_API_KEY` when present.
* `lib/api.ts` — typed fetch client and `ApiError`.
* `lib/ws.ts` — WebSocket subscription helper (`subscribe`, `candle_update`,
  `signal`).
* `components/` — `Chart` (lightweight-charts), `ScorePanel`, `StatCard`,
  `SymbolSelector`, `TradeTable`.
* Tests in `__tests__/components.test.tsx` cover formatters, panels, table
  ordering/limits, selector callbacks and chart data/markers with a mocked
  chart library.

## 5. Persistence

`sql/schema.sql` defines runs, trades, signals, structure events, order
blocks, FVGs, liquidity levels, sweeps, equity curve, market data cache, grid
jobs and plugins. `sql/migrations/002_add_run_metadata.sql` adds provenance
columns and reporting views. The FastAPI server persists run payloads to
PostgreSQL when `DATABASE_URL` is configured, with a bounded in-memory fallback
for local development.

## 6. Design principles

1. **Causality over convenience** — no feature may read a future bar.
2. **One semantic reference** — native implementations mirror Python and are
   tested against documented fill semantics.
3. **Fail soft on accelerators** — missing Rust/C++ simply falls back to Python.
4. **Strict JSON** — every exported payload is serialisable with
   `allow_nan=False`.
5. **Honest documentation** — verification tables state what was actually run.
