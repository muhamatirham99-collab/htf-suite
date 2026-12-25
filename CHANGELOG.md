# Changelog

All notable changes to this project are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the project uses
[Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Planned
- Persist FastAPI runs and grid jobs directly into PostgreSQL.
- Live stream ticks from the Go gateway into `/stream` and the dashboard.
- Prebuilt Rust wheels and C++ binaries in GitHub Releases.
- Walk-forward evaluation harness and stability reports.

## [1.0.0] — 2026-12-25

**Multi-Language GA.** First public, portfolio-ready release.

### Added — Python core (`python/`)
- Anti-repaint HTF resampling and `merge_asof` on `available_at = timestamp + htf_interval`, with truncation and future-perturbation proofs.
- Market-structure engine: confirmed swings, BOS/CHoCH events, dealing range with premium/equilibrium/discount zones.
- Smart-money features: order blocks with break confirmation and mitigation, fair value gaps with fill percentage, liquidity levels and reclaimed sweeps.
- Nine-factor weighted confluence scorer (HTF trend, HTF candle, range position, liquidity sweep, FVG, order block, structure, momentum, volume) with normalised score in `[-1, 1]`.
- Event-driven ATR backtester: long/short, stop-before-target intrabar priority, gap fills at open, timeout, signal-flip, end-of-data exits, taker fees and slippage, risk-based sizing.
- Metrics: win rate, profit factor, expectancy, avg R, gross profit/loss, fees, max drawdown, Sharpe, Sortino, Calmar, recovery factor, exit-reason stats.
- Click + Rich CLI: `analyze`, `grid`, `serve`, `fetch`, `plugins`, `version`.
- Export bundle: strict JSON report, signals/trades/equity CSVs, config snapshot, BibTeX citation, styled Matplotlib chart, README index, optional ZIP.
- FastAPI service: `/health`, `/version`, `/symbols`, `/analyze`, `/backtest`, `/grid`, `/runs`, `/runs/{id}`, WebSocket `/stream`; optional API key, sliding-window rate limit, CORS, bounded in-memory run store.
- `/analyze` response now includes `candles` (timestamp, OHLCV) powering the dashboard chart.
- Plugin SDK: `IndicatorPlugin`, `ScorerPlugin`, `BacktestPlugin`, `@plugin` registry, `htf.plugins` entry-point discovery.
- **135 tests** covering causality, features, backtest, metrics, data loading, CLI, API and plugins.

### Added — Rust (`rust/`)
- `htf_native` PyO3 0.22 (abi3-py310) module: `detect_swings`, `detect_fvg`, `ema`, `atr`, `backtest`, `native_version`, `__version__`.
- Pure-Rust parity backtester with unit tests covering target, stop priority, gaps, shorts, fees, timeout, EOD, signal flip and empty/missing-ATR inputs.
- Criterion-style timing bench harness (`benches/benchmarks.rs`) at 10k–1M bars.

### Added — C++ (`cpp/`)
- C++17 static core (indicators, backtester, config merge, statistics) and `htf_grid` JSON-lines stdin/stdout grid engine with optional OpenMP parallelisation.
- Deterministic ranking with parameter tie-breaks and null-safe non-finite scores.
- Self-contained unit test binary registered with CTest.

### Added — Go (`go/`)
- Stdlib-only ingestion gateway: Binance and Bybit OHLCV clients with backward pagination, validation, deduplication and bounded retries with exponential backoff.
- REST endpoints `/health`, `/ohlcv`, `/symbols` and SSE `/stream`; optional one-shot fetch mode.
- Minimal RESP2 Redis cache (`GET` / `SET ... PX`, AUTH) with graceful bypass on failure.
- Unit tests for interval mapping, pagination, retry policy, dedupe, cache and handlers.

### Added — Web dashboard (`web/`)
- Next.js 14 App Router, React 18, strict TypeScript, Tailwind CSS dark terminal theme.
- `lightweight-charts` candlestick chart with signal arrows and trade entry/exit markers.
- Nine-factor score panel with signed meter, stat cards, controls bar, trade ledger, live stream banner.
- Server-side `/api/proxy/*` route to FastAPI with optional API-key injection; typed API and WebSocket clients.
- Jest + Testing Library suite with mocked chart library; ESLint/typecheck/build scripts.

### Added — Platform and docs
- PostgreSQL schema, numbered migrations, seed data, reporting views (`sql/`).
- Docker Compose stack and multi-stage Dockerfiles for API, web, Go gateway; nginx sample proxy.
- GitHub Actions workflow definitions for CI (Python 3.10–3.12, Rust, C++, Go, web, SQL), releases and security checks under `ci/workflows/` (activate by copying to `.github/workflows/`; see `ci/README.md`).
- README with architecture diagram, badges, generated chart, API and verification tables.
- Docs: architecture, anti-repaint proof, API reference + OpenAPI 3.1 spec, plugins, deployment, development, troubleshooting, four tutorials.
- Example profiles (conservative/aggressive), 24-combination grid and reproducible outputs.
- MIT core license, Apache-2.0 for native modules, NOTICE, citation metadata, contributing guide, code of conduct, security policy, issue/PR templates.

### Known limitations
- The web stream and CLI demo use deterministic synthetic ticks; live exchange streaming through the Go gateway is not wired into `/stream` yet.
- FastAPI run history and grid job cache are in-memory and per-process; PostgreSQL schema is not written synchronously.
- Rust/C++/Go/web components were not compiled locally (toolchains unavailable on the build workstation) and their workflow definitions under `ci/workflows/` had not run at release time because the publishing token lacked GitHub Workflows permission. No lock files are committed for v1.0.0.

[Unreleased]: https://github.com/muhamatirham99-collab/htf-suite/compare/v1.0.0...HEAD
[1.0.0]: https://github.com/muhamatirham99-collab/htf-suite/releases/tag/v1.0.0
