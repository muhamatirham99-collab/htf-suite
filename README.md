<div align="center">

# HTF Trading Suite

### Multi-Language Edition · v1.0.0

**An anti-repaint, higher-timeframe confluence engine for crypto markets — nine weighted factors, ATR-based backtesting, and a typed dashboard, built across Python, Rust, C++, Go and TypeScript.**

[![Release](https://img.shields.io/github/v/release/muhamatirham99-collab/htf-suite?color=38bdf8)](https://github.com/muhamatirham99-collab/htf-suite/releases)
[![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-3776AB?logo=python&logoColor=white)](python/pyproject.toml)
[![Rust 1.75+](https://img.shields.io/badge/rust-1.75%2B-000000?logo=rust&logoColor=white)](rust/Cargo.toml)
[![C++17](https://img.shields.io/badge/C%2B%2B-17-00599C?logo=cplusplus&logoColor=white)](cpp/CMakeLists.txt)
[![Go 1.21+](https://img.shields.io/badge/go-1.21%2B-00ADD8?logo=go&logoColor=white)](go/go.mod)
[![Next.js 14](https://img.shields.io/badge/Next.js-14-000000?logo=nextdotjs&logoColor=white)](web/package.json)
[![License: MIT](https://img.shields.io/badge/license-MIT-22c55e)](LICENSE)
[![Native: Apache-2.0](https://img.shields.io/badge/native-Apache--2.0-f59e0b)](NOTICE)

[Quick start](#quick-start) · [Architecture](#architecture) · [CLI](#cli-tour) · [API](#http-api) · [Dashboard](#dashboard) · [Documentation](#documentation) · [Verification](#verification-status)

</div>

---

![HTF Trading Suite engine output — confluence chart with structure, order blocks, FVGs, signals and trades](docs/assets/chart.png)

<p align="center"><sub>Deterministic demo output: 4,000 bars, seed 42 — 250 signals, 128 closed trades, 57.81 % win rate, 2.105 profit factor, +90.40 % net PnL on synthetic data. Generated locally by <code>htf analyze --demo --rows 4000 --seed 42</code>.</sub></p>

## Why this exists

Most retail "multi-timeframe" scripts repaint: they join a higher-timeframe
(HTF) candle onto lower-timeframe (LTF) bars using the HTF candle's *open*
timestamp, so an LTF signal emitted at 12:15 appears to have "known" the 16:00
HTF close. Backtests look excellent and live results do not.

HTF Trading Suite makes the opposite guarantee a first-class invariant:

> **Signals emitted on bar `i` are identical after every bar after `i` is deleted.**
> HTF candles are visible only at `timestamp + htf_interval` (`available_at`), merged with
> `pandas.merge_asof(..., direction="backward")`.

That invariant is tested directly (`python/tests/test_anti_repaint.py`) and
proven end-to-end: the pipeline is re-run on truncated data and compared bar
for bar with the full-history run.

On top of that foundation, the suite combines nine weighted confluence factors
into a signed score in `[-1, +1]`, converts confirmed scores into ATR-sized
long/short trades with realistic fees and slippage, and exposes the result
through a Rich CLI, a FastAPI service with WebSocket ticks, and a Next.js
dashboard.

## Feature highlights

| Area | What you get |
| --- | --- |
| **Anti-repaint HTF merge** | `available_at = timestamp + interval`, backward `merge_asof`, truncation proof and unit tests. |
| **Market structure** | Confirmed swing highs/lows, BOS / CHoCH events with strength, dealing range with premium / equilibrium / discount zones. |
| **Smart-money concepts** | Order blocks (with break confirmation and mitigation), fair value gaps with fill tracking, liquidity levels and reclaim sweeps. |
| **Nine-factor scoring** | `htf_trend`, `htf_candle`, `range_position`, `liquidity_sweep`, `fvg`, `order_block`, `structure`, `momentum`, `volume` — signed, weighted, configurable. |
| **ATR backtester** | Long/short, stop/target/timeout/signal-flip/EOD exits, stop-before-target intrabar priority, gap fills at open, taker fees and slippage, risk-based sizing. |
| **Analytics** | Win rate, profit factor, expectancy, avg R, Sharpe, Sortino, Calmar, recovery factor, drawdown, exit-reason breakdown. |
| **CLI + reports** | Rich terminal panels, JSON report, signals/trades/equity CSVs, config snapshot, BibTeX citation, PNG chart, ZIP bundle. |
| **FastAPI service** | REST endpoints, optional API key, sliding-window rate limit, run store, WebSocket stream, CORS. |
| **Next.js dashboard** | App Router, strict TypeScript, Tailwind design system, candlestick chart with signal/trade markers, factor bars, stat cards, trade ledger, Jest tests. |
| **Polyglot accelerators** | Rust/PyO3 `htf_native` with parity backtester, C++17 `htf_grid` OpenMP grid engine, Go ingestion gateway with retries and optional Redis cache. |
| **Production plumbing** | PostgreSQL schema + migrations + seeds, Docker Compose, multi-stage Dockerfiles, GitHub Actions workflows (`ci/workflows/`, [activate before first run](ci/README.md)), pre-commit, Makefile, docs and tutorials. |

## Architecture

<p align="center">
  <img src="docs/assets/architecture.svg" alt="Architecture: data sources → Go fetcher or Python loader → canonical Python engine → CLI, FastAPI and Next.js dashboard; Rust native extension and C++ grid engine alongside; PostgreSQL persistence" width="100%" />
</p>

```mermaid
flowchart LR
    A[Binance / Bybit REST] --> G[Go fetcher gateway<br/>pagination · retries · Redis cache]
    A --> P[Python DataLoader<br/>CSV · Parquet · synthetic]
    G --> F[FastAPI /htf]
    P --> E[Python Core Engine]
    F --> E
    E --> H[Anti-repaint HTF merge]
    E --> S[9-factor scoring]
    E --> B[ATR backtester]
    R[Rust htf_native] -. optional accelerator .-> E
    C[C++ htf_grid] -. grid search backend .-> E
    E --> CLI[Rich CLI + exports]
    E --> API[FastAPI REST + WS]
    API --> WEB[Next.js dashboard]
    API --> DB[(PostgreSQL)]
```

The **Python engine is the semantic source of truth**. Rust and C++ mirror its
rules for speed; when native modules are absent the Python implementation is
used automatically. See [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md).

```text
htf-suite/
├── python/        # Reference engine, CLI, FastAPI, tests (MIT)
├── rust/          # PyO3 native accelerators + parity backtester (Apache-2.0)
├── cpp/           # C++17 OpenMP grid-search binary + tests (Apache-2.0)
├── go/            # Ingestion gateway, REST/SSE, optional Redis (Apache-2.0)
├── web/           # Next.js 14 + TypeScript + Tailwind dashboard (MIT)
├── sql/           # PostgreSQL schema, migrations, seed data
├── examples/      # Config profiles, grid search, generated reports
├── docs/          # Architecture, anti-repaint proof, API, tutorials
├── docker/        # Multi-stage Dockerfiles for every service
├── .github/       # Issue and pull request templates
├── ci/            # CI, release and security workflows (activate in .github/workflows/)
└── docker-compose.yml
```

## Quick start

**Prerequisites:** Python 3.10+ (tested on 3.12). Optional: Node 20+ for the
dashboard, and Rust / CMake / Go toolchains for native components.

```bash
git clone https://github.com/muhamatirham99-collab/htf-suite.git
cd htf-suite

# 1) Install the core package with API + dev extras
python -m venv .venv
# Windows: .venv\Scripts\activate    |  macOS/Linux: source .venv/bin/activate
pip install -e "python[all,dev]"

# 2) Run the deterministic 4,000-bar demo and export a full bundle
htf analyze --demo --rows 4000 --seed 42 --out reports/demo

# 3) Run the test suite (135 tests)
pytest -q python/tests
```

`htf analyze` writes the report, CSVs, config snapshot, citation, chart and
optional ZIP into `reports/demo`. Use `--csv path/to/ohlcv.csv` instead of
`--demo` to analyse your own data (columns are auto-detected; see
[the custom-data tutorial](docs/tutorials/02_custom_data.md)).

### Run the API and dashboard

```bash
# Terminal 1 — FastAPI on http://localhost:8000 (interactive docs at /docs)
htf serve --host 127.0.0.1 --port 8000

# Terminal 2 — Next.js dashboard on http://localhost:3000
cd web
npm install
npm run dev
```

The dashboard talks to FastAPI through its server-side proxy
(`/api/proxy/*` → `HTF_API_URL`, default `http://localhost:8000`), so no CORS
configuration is needed in the default setup.

Everything together with Docker:

```bash
docker compose up --build
# API: http://localhost:8000/docs · Dashboard: http://localhost:3000 · Fetcher: http://localhost:8080/health
```

## CLI tour

```text
$ htf version
┌───────────────────────── HTF Trading Suite v1.0.0 ─────────────────────────┐
│   version                                                           1.0.0  │
│   release                                               Multi-Language GA  │
│   rust                                       unavailable (Python fallback) │
│   cpp                                        unavailable (Python fallback) │
│   go                                                        1.0.0 (source) │
│   license                         MIT (core) / Apache-2.0 (native modules) │
└─────────────────────────────────────────────────────────────────────────────┘

$ htf analyze --demo --rows 4000 --seed 42 --out reports/demo
Signals: 250 (183 long / 67 short)   Trades: 128   Win rate: 57.81%
Profit factor: 2.11   Net PnL: +9,039.81 (+90.40%)   Max DD: -7.83%
✓ Report · Signals CSV · Trades CSV · Equity CSV · Config · Citation · Chart
```

| Command | Purpose |
| --- | --- |
| `htf analyze` | Full pipeline + export bundle (demo, CSV or Parquet). |
| `htf grid` | Rank parameter combinations by a chosen metric; Python or C++ backend. |
| `htf serve` | Start the FastAPI REST + WebSocket service. |
| `htf fetch` | Download OHLCV from Binance/Bybit through the Go gateway or Python HTTP. |
| `htf plugins` | List registered indicator/scorer/backtest plugins. |
| `htf version` | Version, platform and native-component availability (`--json`). |

Example — constrained grid search ranked by Sharpe:

```bash
htf grid --rows 2000 --seed 42 \
  --config examples/configs/conservative.yaml \
  --grid-file examples/configs/grid_small.yaml \
  --metric sharpe --out reports/grid
# 24 combinations → best: confluence_threshold=0.50, cooldown_bars=4, stop_atr_mult=1.5 → Sharpe 17.54
```

Reproducible outputs for the default, conservative, aggressive and grid runs
live in [`examples/`](examples/README.md).

## HTTP API

Base URL `http://localhost:8000`. Interactive OpenAPI docs are served at
`/docs`; the full reference (including WebSocket protocol) is in
[`docs/API.md`](docs/API.md) and [`docs/API_SPEC.yaml`](docs/API_SPEC.yaml).

| Method | Path | Description |
| --- | --- | --- |
| `GET` | `/health` | `{status, version, uptime_sec}` — always public. |
| `GET` | `/version` | Python, Rust and C++ component availability. |
| `GET` | `/symbols` | Supported symbols, exchanges and timeframes. |
| `POST` | `/analyze` | Run pipeline; returns meta, config, summary, dealing range, stats, signals, trades and candles. |
| `POST` | `/backtest` | Backtest-only response: meta, summary, stats, trades, equity curve. |
| `POST` | `/grid` | Grid search across config fields; returns ranked rows and best combination. |
| `GET` | `/runs` | List stored runs (`symbol`, `status`, `limit` filters). |
| `GET` / `DELETE` | `/runs/{run_uuid}` | Fetch or delete one run. |
| `WS` | `/stream` | Subscribe to demo tick updates: `candle_update` and `signal` events. |

```bash
curl -s -X POST http://localhost:8000/analyze \
  -H 'Content-Type: application/json' \
  -d '{"demo":true,"demo_rows":2000,"ltf":"15min","htf":"4h","confluence":0.55}' | jq '{run_id, stats: .stats | {n_trades, win_rate, profit_factor, net_pnl}}'
```

Security knobs (environment): `HTF_API_KEY` enables the `x-api-key` check,
`HTF_RATE_LIMIT` sets requests per minute per client (default `100`, `0`
disables), and `HTF_CORS_ORIGINS` controls CORS. `/health`, `/docs`,
`/redoc` and `/openapi.json` stay public.

## Dashboard

The `web/` app is a dark, data-dense trading terminal built with Next.js 14
(App Router), React 18, strict TypeScript, Tailwind CSS and TradingView's
`lightweight-charts`:

* **Control bar** — symbol, exchange, LTF/HTF, demo bar count and confluence
  threshold, plus "Run analysis" and "Start live stream".
* **Performance cards** — Net P&L, win rate, profit factor, max drawdown,
  Sharpe/Sortino/Calmar and trade count.
* **Price chart** — candles with long/short signal arrows and trade entry/exit
  markers, backed by the `candles` array returned from `/analyze`.
* **Score panel** — latest signal, signed `-1 … +1` score meter, all nine
  factor bars in canonical order, dealing-range zone and live tick banner.
* **Trade ledger** — newest trades first with side, times, prices, P&L, R
  multiple, exit reason and bars held.

```bash
cd web
npm run typecheck   # tsc --noEmit
npm test            # Jest + Testing Library (lightweight-charts mocked)
npm run build       # production standalone build
```

Details: [`web/README.md`](web/README.md).

## Multi-language components

| Component | Stack | Status | Entry point |
| --- | --- | --- | --- |
| **Core engine + CLI + API** | Python 3.10+, pandas, Click, Rich, FastAPI | **Executed locally**: 135 tests pass; demo exports generated | `python/htf_suite/` |
| **Rust extension** | Rust 1.75+, PyO3 0.22 (abi3), maturin | Source complete; build & smoke test defined in `ci/workflows/ci.yml` | `rust/src/lib.rs` |
| **C++ grid engine** | C++17, CMake 3.20+, optional OpenMP | Source complete; build & CTest defined in `ci/workflows/ci.yml` | `cpp/src/main.cpp` |
| **Go ingestion gateway** | Go 1.21, stdlib only | Source complete; vet/test defined in `ci/workflows/ci.yml` | `go/main.go` |
| **Web dashboard** | Next.js 14.2, React 18.3, TypeScript 5.5, Tailwind 3.4 | Source complete; typecheck, Jest and build defined in `ci/workflows/ci.yml` | `web/app/page.tsx` |
| **SQL schema** | PostgreSQL 15+ | Authored against the engine payloads; validation job defined in `ci/workflows/ci.yml` | `sql/schema.sql` |

The native Rust/C++/Go/Node toolchains were not installed on the workstation
where this release was assembled, so those four components were not compiled
locally and no lock files are committed. At release time the publishing token
did not carry **Workflows** permission, so the GitHub Actions definitions were
committed under [`ci/workflows/`](ci/workflows/) instead of `.github/workflows/`
and have **not run yet**; see [`ci/README.md`](ci/README.md) for the one-minute
activation (copy the three files into `.github/workflows/` via the GitHub web
editor, or re-push with a token that has Workflows write permission). The CI
workflow then builds and tests each component on clean hosted runners. The
Python engine, demo runs, exports, chart, SQL files and all documentation were
verified locally.

### Native Rust: `htf_native`

```bash
python -m pip install maturin
maturin develop --release --manifest-path rust/Cargo.toml
python -c "import htf_native; print(htf_native.native_version())"
cargo test --manifest-path rust/Cargo.toml --no-default-features --lib
```

Functions: `native_version`, `detect_swings`, `detect_fvg`, `ema`, `atr`,
`backtest` (stop-before-target, gap fills, signal flip, timeout, EOD, fees and
slippage) and `__version__`. `python/htf_suite/native.py` picks it up when
installed and falls back silently to pure Python otherwise.

### Native C++: `htf_grid`

```bash
cmake -S cpp -B cpp/build -DHTF_BUILD_TESTS=ON -DCMAKE_BUILD_TYPE=Release
cmake --build cpp/build -j
ctest --test-dir cpp/build --output-on-failure
# The binary reads one JSON job from stdin with a CSV path, base config and grid:
printf '%s' '{"csv_path":"data/BTCUSDT_15m.csv","base_config":{"ltf":"15min","htf":"4h"},"grid":{"confluence_threshold":[0.5,0.55]},"metric":"sharpe"}' | ./cpp/build/htf_grid
```

The binary reads one JSON job from stdin (`csv_path` is required, plus
`base_config`, `grid` and `metric`), expands the Cartesian grid, runs the
backtest engine per combination and writes ranked JSON matching the Python grid
result shape. The Python `htf grid --backend cpp` path generates the CSV and
shells out to this binary when present.

### Go gateway

```bash
cd go
go test ./...
go run . --version
go run . --addr :8080 --redis localhost:6379     # REST + SSE gateway
go run . --symbol BTCUSDT --exchange binance --timeframe 15min --limit 500   # one-shot fetch
```

Endpoints: `GET /health`, `GET /ohlcv?exchange=binance&symbol=BTCUSDT&timeframe=15min&limit=500`,
`GET /symbols`, `GET /stream?...` (Server-Sent Events). Upstream Binance and
Bybit fetching paginates backwards with bounded retries and exponential
backoff, caches responses in Redis when configured (TTL default 30 s), and
degrades gracefully when Redis or the exchange is unreachable.

## Verification status

| Check | Result |
| --- | --- |
| Python test suite (`pytest -q`) | **135 passed** locally, including anti-repaint truncation proofs and API tests |
| Demo pipeline (4,000 bars, seed 42) | 250 signals (183 L / 67 S) → 128 trades, 57.81 % win rate, PF 2.105, net PnL +$9,039.81 (+90.40 %), max DD −7.83 %, Sharpe 13.72 |
| Exit distribution | 71 target · 52 stop · 4 timeout · 1 end-of-data |
| Export bundle | `report.json`, `signals.csv`, `trades.csv`, `equity.csv`, `config.json`, `CITATION.bib`, `chart.png`, `README.txt` |
| Grid search (24 combos, 2,000 bars) | Best Sharpe **17.54** at `confluence_threshold=0.50`, `cooldown_bars=4`, `stop_atr_mult=1.5` |
| Native/web/SQL builds | Workflow definitions provided in `ci/workflows/`; **not executed yet** (pending activation, see [`ci/README.md`](ci/README.md)) |

Reproduce the Python checks yourself:

```bash
PYTHONPATH=python python -m pytest -q python/tests
PYTHONPATH=python python -m htf_suite analyze --demo --rows 4000 --seed 42 --out reports/demo
```

> Synthetic demo results are deterministic given the seed and are not
> representative of live trading. Native modules are optional accelerators;
> results should match the Python reference within floating-point tolerance.

## Documentation

| Document | Contents |
| --- | --- |
| [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) | Component map, data flow, module responsibilities, extension points. |
| [`docs/ANTI_REPAINT.md`](docs/ANTI_REPAINT.md) | The latency rule, mathematical statement, tests and how to audit it. |
| [`docs/API.md`](docs/API.md) · [`docs/API_SPEC.yaml`](docs/API_SPEC.yaml) | REST endpoints, request/response fields, WebSocket protocol, error model. |
| [`docs/PLUGINS.md`](docs/PLUGINS.md) | Custom scorers, indicators and backtest plugins via entry points. |
| [`docs/DEPLOYMENT.md`](docs/DEPLOYMENT.md) | Docker Compose, environment variables, reverse proxy, hardening. |
| [`docs/DEVELOPMENT.md`](docs/DEVELOPMENT.md) | Toolchains, local commands, test strategy, coding standards. |
| [`docs/TROUBLESHOOTING.md`](docs/TROUBLESHOOTING.md) | Common failures and fixes across runtimes. |
| [`docs/tutorials/01_quickstart.md`](docs/tutorials/01_quickstart.md) | Zero-to-dashboard walkthrough. |
| [`docs/tutorials/02_custom_data.md`](docs/tutorials/02_custom_data.md) | Loading your own OHLCV CSV/Parquet. |
| [`docs/tutorials/03_grid_search.md`](docs/tutorials/03_grid_search.md) | Running and interpreting grid searches. |
| [`docs/tutorials/04_plugins.md`](docs/tutorials/04_plugins.md) | Writing and registering a custom scorer. |
| [`CONTRIBUTING.md`](CONTRIBUTING.md) · [`CODE_OF_CONDUCT.md`](CODE_OF_CONDUCT.md) · [`SECURITY.md`](SECURITY.md) | How to contribute, community expectations, vulnerability reporting. |
| [`CHANGELOG.md`](CHANGELOG.md) | Release history. |

## Roadmap

- [x] v1.0.0 — anti-repaint engine, 9 factors, backtester, CLI, API, Rust/C++/Go components, dashboard, Docker, workflow definitions.
- [ ] Activate `ci/workflows/` in `.github/workflows/` and publish the first green CI run.
- [ ] Persist runs/backtests directly from FastAPI into PostgreSQL (schema is ready).
- [ ] Replace demo `/stream` ticks with live Go gateway ticks via a shared queue.
- [ ] Publish Rust wheels and C++ binaries for Linux/macOS/Windows.
- [ ] Walk-forward / out-of-sample evaluation harness and parameter stability reports.
- [ ] Plugin marketplace examples and additional exchanges.

## Disclaimer

This software is provided for **research and educational purposes only**.
Nothing in this repository is financial advice, a solicitation, or a guarantee
of future results. Backtests — especially on synthetic data — are simplified
models that omit liquidity constraints, exchange outages, funding, market
impact and behavioural effects. Trading leveraged crypto derivatives carries a
substantial risk of loss. You are solely responsible for how you use this
software. See [`LICENSE`](LICENSE) for the warranty disclaimer.

## License

* Core engine, CLI/API, dashboard, SQL and documentation: **MIT** — see [`LICENSE`](LICENSE).
* Native modules (`rust/`, `cpp/`, `go/`): **Apache License 2.0** — see [`NOTICE`](NOTICE) and the license headers in each directory.

## Citation

```bibtex
@software{htf_suite,
  title        = {HTF Trading Suite: Multi-Language Edition},
  author       = {{HTF Suite Contributors}},
  year         = {2026},
  version      = {1.0.0},
  publisher    = {GitHub},
  url          = {https://github.com/muhamatirham99-collab/htf-suite},
  note         = {Python, Rust, C++, Go and TypeScript. MIT (core) / Apache-2.0 (native modules).}
}
```

Repo metadata is also available in [`CITATION.cff`](CITATION.cff).

<div align="center"><sub>Built with care for reproducible quantitative research — and for the engineers who read the code afterwards.</sub></div>
