# htf-native

PyO3 extension module (`htf_native`) that accelerates the HTF Trading Suite's
hot loops in Rust. The Python package always ships a pure-Python fallback, so
this crate is strictly optional at runtime.

## Build

```bash
pip install maturin
maturin develop --release --manifest-path rust/Cargo.toml   # local dev
maturin build  --release --manifest-path rust/Cargo.toml    # wheel
```

## Exposed API (`import htf_native`)

| Function | Description |
|---|---|
| `detect_swings(high, low, lookback=5)` | Confirmed fractal swing indices `(high_indices, low_indices)` |
| `detect_fvg(high, low, min_size_pct=0.05)` | Raw FVG candidates `[(index, direction, top, bottom), ...]` |
| `ema(values, period)` | Causal EMA (`min_periods=1`, `adjust=False`) |
| `atr(high, low, close, period=14)` | Wilder ATR |
| `backtest(...)` | ATR stop / R-target backtest with fees and slippage |
| `native_version()` / `__version__` | Crate version string |

## Test & benchmark

```bash
cargo test  --no-default-features --manifest-path rust/Cargo.toml
cargo bench --no-default-features --manifest-path rust/Cargo.toml
```

Licensed under Apache-2.0 (see the repository `NOTICE` and `LICENSE`).
