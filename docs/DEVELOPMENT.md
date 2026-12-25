# Development Guide

## Toolchains

| Component | Required version | Used for |
| --- | --- | --- |
| Python | 3.10+ (3.12 recommended) | Core engine, CLI, API, tests |
| Rust | 1.75+ with `maturin` | `htf_native` PyO3 extension |
| C++ | C++17 compiler, CMake 3.20+, optional OpenMP | `htf_grid` binary and tests |
| Go | 1.21+ | Ingestion gateway |
| Node.js / npm | Node 20+, npm 10+ | Next.js dashboard and Jest |
| PostgreSQL | 15+ (optional) | Schema validation and persistence |
| Docker | optional | Compose stack |

## Repository layout

See the tree in the root `README.md` and the module map in
`docs/ARCHITECTURE.md`. Key conventions:

* Python lives under `python/htf_suite/` with tests in `python/tests/`.
* Native code under `rust/`, `cpp/`, `go/` is Apache-2.0; core/web is MIT.
* Generated artifacts (`__pycache__`, `.pytest_cache`, `target/`, `build/`,
  `node_modules/`, `.next/`, `dist/`, local `reports/`) are gitignored.
* Lock files for Rust (`Cargo.lock`), Node (`package-lock.json`) and Go
  (`go.sum`) are not committed in v1.0.0; CI (once activated from
  `ci/workflows/`) and Docker builds resolve dependencies in the runner. Go
  uses only the standard library.

## Python

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate  |  macOS/Linux: source .venv/bin/activate
pip install -e "python[all,dev]"

# Run the suite
pytest -q python/tests
pytest -q python/tests/test_anti_repaint.py -vv

# Lint / format checks
ruff check python/htf_suite python/tests

# CLI smoke
htf version
htf analyze --demo --rows 500 --seed 42 --out reports/smoke

# Build distributions
python -m build python
```

Test strategy:

* `test_anti_repaint.py` — causality proofs (truncation, perturbation, HTF readiness).
* `test_htf.py` — resampling, availability, merge behaviour, helper checks.
* `test_swings.py`, `test_structure.py`, `test_ob.py`, `test_fvg.py`,
  `test_liquidity.py`, `test_premium_discount.py`, `test_confluence.py`,
  `test_signals.py` — feature-level unit tests with deterministic fixtures.
* `test_backtest.py`, `test_metrics.py` — fill priority, fees, exits, statistics.
* `test_data.py` — loader validation and repair paths.
* `test_cli.py` — Click commands and exports.
* `test_api.py` — FastAPI endpoints, auth/rate limit, WebSocket stream.

When changing core semantics, adjust the Python reference first, add tests,
then mirror the change in Rust/C++ and update `docs/ARCHITECTURE.md` §2.2.

## Rust extension

```bash
cd rust
cargo test --no-default-features --lib     # pure-Rust unit tests (no Python link)
cargo bench                                 # optional timing harness
pip install maturin
maturin develop --release                   # builds and installs htf_native
python -c "import htf_native; print(htf_native.native_version())"
```

`extension-module` is a default feature for maturin builds. Unit tests disable
default features so the test binary links Python normally. Python calls into
`htf_native` are optional and guarded by `htf_suite/native.py`.

## C++ grid engine

```bash
cmake -S cpp -B cpp/build -DCMAKE_BUILD_TYPE=Release -DHTF_BUILD_TESTS=ON
cmake --build cpp/build -j
ctest --test-dir cpp/build --output-on-failure
./cpp/build/htf_grid --version
echo '{"grid":{"confluence_threshold":[0.5,0.55]},"metric":"sharpe"}' | ./cpp/build/htf_grid
```

Disable OpenMP with `-DHTF_USE_OPENMP=OFF` on toolchains without it. The
binary reads a single JSON job from stdin and writes ranked JSON to stdout;
diagnostics go to stderr.

## Go gateway

```bash
cd go
go vet ./...
go test ./...
go run . --version
```

Standard library only. Timeframe mapping (`15min`→`15m` on Binance, `15` on
Bybit) is table-driven; add new intervals in both maps plus tests.

## Web dashboard

```bash
cd web
npm install
npm run typecheck
npm test -- --watchAll=false
npm run build
```

* Next.js 14 App Router, React 18, strict TypeScript.
* Tailwind tokens and component classes live in `app/globals.css` and
  `tailwind.config.js`.
* API contracts live in `lib/types.ts` and must stay in sync with
  `docs/API.md` and the FastAPI Pydantic models.
* `next-env.d.ts` is generated and gitignored. Run `next build` once if
  `tsc --noEmit` complains before the first build.
* Jest uses `next/jest` with jsdom; `jest.setup.ts` provides jest-dom matchers
  and a `ResizeObserver` stub. `lightweight-charts` is mocked in tests.

## SQL

```bash
psql "$DATABASE_URL" -f sql/schema.sql
psql "$DATABASE_URL" -f sql/migrations/002_add_run_metadata.sql
psql "$DATABASE_URL" -f sql/seeds/sample.sql
```

Keep `sql/schema.sql` and `sql/migrations/001_init.sql` identical. New schema
changes go into numbered migrations; do not rewrite `001_init.sql`.

## Git hooks and conventions

```bash
pip install pre-commit
pre-commit install
pre-commit run --all-files
```

* Conventional commit prefixes (`feat:`, `fix:`, `docs:`, `test:`, `chore:`).
* No secrets or real API keys in commits, fixtures, screenshots or logs.
* New text files are UTF-8 (LF preferred; Windows CRLF is tolerated).
* Update `CHANGELOG.md` under `[Unreleased]` for user-visible changes.
* Every new feature needs tests and a docs update. For causality-sensitive
  changes, include a truncation test.

## Definition of done

- [ ] Python tests and Ruff pass locally.
- [ ] Affected native/web targets build and test (or state explicitly that the
      toolchain was unavailable and which workflow in `ci/workflows/` covers
      the check once activated).
- [ ] Docs, examples and API contract updated.
- [ ] No generated caches, secrets or environment files staged.
- [ ] `git diff` reviewed for accidental binary or large output files.
