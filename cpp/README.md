# HTF Grid Engine — C++17

High-throughput parameter grid-search backend for the HTF Trading Suite. It
evaluates every parameter combination with the same causal pipeline as the
Python reference engine (HTF bias resampled by `available_at`, confirmed
fractal swings, BOS/CHoCH structure, order blocks, fair value gaps, liquidity
pools & sweeps, premium/discount, nine-factor weighted confluence, cooldown
signal gating and the ATR backtest).

The Python package discovers the binary automatically on `PATH` (`htf_grid` /
`htf_grid.exe`) or through the `HTF_CPP_BIN` environment variable. When the
binary is missing or fails, `htf grid --backend cpp` falls back to the Python
engine without error.

## Build

```bash
cmake -S cpp -B cpp/build -DCMAKE_BUILD_TYPE=Release -DHTF_BUILD_TESTS=ON
cmake --build cpp/build -j
ctest --test-dir cpp/build --output-on-failure
```

Requirements: CMake ≥ 3.20 and any C++17 compiler (GCC ≥ 10, Clang ≥ 12,
MSVC ≥ 2019). OpenMP is optional and picked up automatically when present.
There are no third-party dependencies — JSON parsing/serialization lives in
`include/json.hpp`.

To expose the binary to the Python CLI:

```bash
export HTF_CPP_BIN="$PWD/cpp/build/htf_grid"
htf grid --rows 4000 --backend cpp --metric sharpe
```

## Protocol

The binary is a pure stdin → stdout filter:

```jsonc
// stdin
{
  "csv_path": "/tmp/data.csv",          // header: timestamp,open,high,low,close,volume
  "base_config": { "ltf": "15min", "htf": "4h", "stop_atr_mult": 1.5, ... },
  "grid": { "stop_atr_mult": [1.0, 1.5, 2.0], "target_r_mult": [1.5, 2.0] },
  "metric": "sharpe"
}
// stdout
{
  "job_id": "grid_cpp",
  "metric": "sharpe",
  "backend": "cpp",
  "n_combinations": 6,
  "n_completed": 6,
  "best": { "params": { ... }, "score": 2.31, "stats": { ... } },
  "results": [ { "params": { ... }, "score": 2.31, "stats": { ... }, "summary": { ... } } ]
}
```

Rankable metrics: `sharpe`, `sortino`, `profit_factor`, `net_pnl`,
`net_pnl_pct`, `win_rate`, `avg_r`, `expectancy`, `calmar`, `recovery_factor`,
`max_drawdown_pct`, `final_equity`. Invalid combinations are skipped and
counted in `n_combinations - n_completed`. Any error exits non-zero with a
diagnostic on stderr so the Python orchestrator can fall back.

```bash
./cpp/build/htf_grid --version
# {"name":"htf_grid","version":"1.0.0","backend":"cpp"}
```

## Layout

| Path | Purpose |
| --- | --- |
| `include/json.hpp` | Dependency-free JSON value/parser/serializer |
| `include/indicators.hpp`, `src/indicators.cpp` | EMA, true range, Wilder ATR, rolling max/min/mean, fractal swings, FVG candidates |
| `include/backtest.hpp`, `src/backtest.cpp` | ATR backtest engine + performance statistics |
| `include/engine.hpp`, `src/engine.cpp` | Causal nine-factor pipeline, config overrides & CSV loader |
| `src/main.cpp` | Grid expansion, OpenMP evaluation, ranking & JSON protocol |
| `tests/test_indicators.cpp` | Self-contained unit & end-to-end tests (`ctest`) |

## Semantic parity

The engine intentionally mirrors the Python implementation on exit priority
(stop before target inside a bar), gap fills at the open, intrabar funding
flows, `cooldown_bars` signal gating, HTF readiness (only completed HTF
candles are visible) and confirmed-only swings/structure. Minor floating-point
differences in ranking order are possible; statistics are expected to agree to
within normal double-precision tolerance.

## License

Apache-2.0 (see `rust/` and `NOTICE` for the native components; the Python
core remains MIT).
