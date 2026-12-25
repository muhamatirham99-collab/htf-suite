//! `htf_native` — PyO3 extension module for the HTF Trading Suite.
//!
//! The Python package `htf_suite` imports this module lazily. When it is not
//! installed, every routine falls back to pure Python/numpy with identical
//! semantics. Build with `maturin develop --release --manifest-path rust/Cargo.toml`.

use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;

pub mod backtest_engine;
pub mod indicators;
pub mod utils;

fn same_len(name_a: &str, a: usize, name_b: &str, b: usize) -> PyResult<()> {
    if a != b {
        return Err(PyValueError::new_err(format!(
            "{name_a} and {name_b} must have the same length (got {a} and {b})"
        )));
    }
    Ok(())
}

/// Return the crate version string (`"1.0.0"`).
#[pyfunction]
fn native_version() -> &'static str {
    utils::VERSION
}

/// Detect confirmed fractal swing highs and lows.
///
/// Returns `(high_indices, low_indices)`. Index `i` is only confirmed once
/// `lookback` bars have closed after it (`confirmed_at = i + lookback`).
#[pyfunction]
#[pyo3(signature = (high, low, lookback = 5))]
fn detect_swings(high: Vec<f64>, low: Vec<f64>, lookback: usize) -> PyResult<(Vec<usize>, Vec<usize>)> {
    same_len("high", high.len(), "low", low.len())?;
    if lookback == 0 {
        return Err(PyValueError::new_err("lookback must be >= 1"));
    }
    Ok(indicators::detect_swings(&high, &low, lookback))
}

/// Detect three-candle Fair Value Gaps.
///
/// Returns raw candidates `(index, direction, top, bottom)` where `direction`
/// is `1` (bullish) or `-1` (bearish). Fill tracking happens in Python.
#[pyfunction]
#[pyo3(signature = (high, low, min_size_pct = 0.05))]
fn detect_fvg(high: Vec<f64>, low: Vec<f64>, min_size_pct: f64) -> PyResult<Vec<(usize, i8, f64, f64)>> {
    same_len("high", high.len(), "low", low.len())?;
    if !min_size_pct.is_finite() || min_size_pct < 0.0 {
        return Err(PyValueError::new_err("min_size_pct must be a finite number >= 0"));
    }
    Ok(indicators::detect_fvg(&high, &low, min_size_pct))
}

/// Causal exponential moving average (`span` period, `min_periods = 1`).
#[pyfunction]
fn ema(values: Vec<f64>, period: usize) -> PyResult<Vec<f64>> {
    if period == 0 {
        return Err(PyValueError::new_err("period must be >= 1"));
    }
    Ok(indicators::ema(&values, period))
}

/// Wilder's Average True Range.
#[pyfunction]
#[pyo3(signature = (high, low, close, period = 14))]
fn atr(high: Vec<f64>, low: Vec<f64>, close: Vec<f64>, period: usize) -> PyResult<Vec<f64>> {
    same_len("high", high.len(), "low", low.len())?;
    same_len("high", high.len(), "close", close.len())?;
    if period == 0 {
        return Err(PyValueError::new_err("period must be >= 1"));
    }
    Ok(indicators::atr(&high, &low, &close, period))
}

/// Native ATR backtest.
///
/// `signals` holds `1` (long), `-1` (short) or `0` (none) per bar. Returns
/// `(trades, equity_curve)` where each trade tuple is
/// `(entry_index, exit_index, direction, entry_price, exit_price, stop, target,
/// size, pnl, r_multiple, bars_held, exit_code)` and exit codes are
/// `1 target, 2 stop, 3 timeout, 4 signal_flip, 5 eod`.
#[pyfunction]
#[allow(clippy::too_many_arguments)]
#[pyo3(signature = (opens, highs, lows, closes, atr, signals, initial_equity = 10_000.0, risk_per_trade = 0.01, fee_pct = 0.0004, slippage_pct = 0.0002, stop_atr_mult = 1.5, target_r_mult = 2.0, max_bars_in_trade = 40))]
fn backtest(
    opens: Vec<f64>,
    highs: Vec<f64>,
    lows: Vec<f64>,
    closes: Vec<f64>,
    atr: Vec<f64>,
    signals: Vec<i8>,
    initial_equity: f64,
    risk_per_trade: f64,
    fee_pct: f64,
    slippage_pct: f64,
    stop_atr_mult: f64,
    target_r_mult: f64,
    max_bars_in_trade: usize,
) -> PyResult<(Vec<(usize, usize, i8, f64, f64, f64, f64, f64, f64, f64, usize, i8)>, Vec<f64>)> {
    let n = opens.len();
    same_len("open", n, "high", highs.len())?;
    same_len("open", n, "low", lows.len())?;
    same_len("open", n, "close", closes.len())?;
    same_len("open", n, "atr", atr.len())?;
    same_len("open", n, "signals", signals.len())?;
    if initial_equity <= 0.0 || !initial_equity.is_finite() {
        return Err(PyValueError::new_err("initial_equity must be > 0"));
    }
    if risk_per_trade <= 0.0 || !risk_per_trade.is_finite() {
        return Err(PyValueError::new_err("risk_per_trade must be > 0"));
    }
    if stop_atr_mult <= 0.0 || target_r_mult <= 0.0 {
        return Err(PyValueError::new_err("stop_atr_mult and target_r_mult must be > 0"));
    }
    let params = backtest_engine::BacktestParams {
        initial_equity,
        risk_per_trade,
        fee_pct,
        slippage_pct,
        stop_atr_mult,
        target_r_mult,
        max_bars_in_trade,
    };
    let out = backtest_engine::run_backtest(&opens, &highs, &lows, &closes, &atr, &signals, &params);
    let rows = out
        .trades
        .iter()
        .map(|t| {
            (
                t.entry_index,
                t.exit_index,
                t.direction,
                t.entry_price,
                t.exit_price,
                t.stop,
                t.target,
                t.size,
                t.pnl,
                t.r_multiple,
                t.bars_held,
                t.exit_code,
            )
        })
        .collect();
    Ok((rows, out.equity_curve))
}

#[pymodule]
fn htf_native(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add("__version__", utils::VERSION)?;
    m.add("__doc__", "Native Rust accelerators for the HTF Trading Suite.")?;
    m.add_function(wrap_pyfunction!(native_version, m)?)?;
    m.add_function(wrap_pyfunction!(detect_swings, m)?)?;
    m.add_function(wrap_pyfunction!(detect_fvg, m)?)?;
    m.add_function(wrap_pyfunction!(ema, m)?)?;
    m.add_function(wrap_pyfunction!(atr, m)?)?;
    m.add_function(wrap_pyfunction!(backtest, m)?)?;
    Ok(())
}
