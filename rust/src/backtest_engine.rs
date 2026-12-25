//! Native ATR backtest engine.
//!
//! Semantics mirror the Python reference engine (`htf_suite.backtest`):
//! * a signal on bar `i` enters at the open of bar `i + 1` with adverse slippage;
//! * the stop is `entry -/+ stop_atr_mult * ATR[i]` and the target is
//!   `entry +/- target_r_mult * stop_distance`;
//! * inside a bar the stop is checked before the target (conservative);
//! * gaps through a level fill at the open, not at the level;
//! * intrabar fees are charged on both sides;
//! * an opposite signal closes the position at the next open and reverses;
//! * positions time out after `max_bars_in_trade` bars and close at the last bar.
//!
//! Exit codes: `1 = target`, `2 = stop`, `3 = timeout`, `4 = signal_flip`, `5 = eod`.

use crate::utils::is_valid;

/// Exit reason encoded as a small integer so it maps cleanly to Python/JSON.
pub const EXIT_TARGET: i8 = 1;
pub const EXIT_STOP: i8 = 2;
pub const EXIT_TIMEOUT: i8 = 3;
pub const EXIT_SIGNAL_FLIP: i8 = 4;
pub const EXIT_EOD: i8 = 5;

/// A completed round-trip trade.
#[derive(Debug, Clone, PartialEq)]
pub struct Trade {
    pub entry_index: usize,
    pub exit_index: usize,
    /// `1` for long, `-1` for short.
    pub direction: i8,
    pub entry_price: f64,
    pub exit_price: f64,
    pub stop: f64,
    pub target: f64,
    pub size: f64,
    pub pnl: f64,
    pub r_multiple: f64,
    pub bars_held: usize,
    pub exit_code: i8,
}

/// Configurable backtest parameters.
#[derive(Debug, Clone, Copy)]
pub struct BacktestParams {
    pub initial_equity: f64,
    pub risk_per_trade: f64,
    pub fee_pct: f64,
    pub slippage_pct: f64,
    pub stop_atr_mult: f64,
    pub target_r_mult: f64,
    pub max_bars_in_trade: usize,
}

impl Default for BacktestParams {
    fn default() -> Self {
        Self {
            initial_equity: 10_000.0,
            risk_per_trade: 0.01,
            fee_pct: 0.0004,
            slippage_pct: 0.0002,
            stop_atr_mult: 1.5,
            target_r_mult: 2.0,
            max_bars_in_trade: 40,
        }
    }
}

/// Result of a backtest run.
#[derive(Debug, Clone)]
pub struct BacktestOutput {
    pub trades: Vec<Trade>,
    pub equity_curve: Vec<f64>,
}

impl BacktestOutput {
    /// Final account equity (last point of the curve, or initial equity when empty).
    pub fn final_equity(&self, initial_equity: f64) -> f64 {
        self.equity_curve.last().copied().unwrap_or(initial_equity)
    }

    /// Net profit and loss (sum of closed trade PnL).
    pub fn net_pnl(&self) -> f64 {
        self.trades.iter().map(|t| t.pnl).sum()
    }
}

fn exit_fill(raw: f64, direction: i8, slippage: f64) -> f64 {
    if direction > 0 {
        raw * (1.0 - slippage)
    } else {
        raw * (1.0 + slippage)
    }
}

/// Run the ATR backtest over OHLCV arrays.
///
/// `signals` holds `1` for a long signal, `-1` for a short signal and `0` for no
/// signal at each bar. `atr` must be aligned with the bars (the ATR value at
/// the signal bar sizes the position). Any missing or non-finite input simply
/// skips the affected signal/entry instead of panicking.
pub fn run_backtest(
    opens: &[f64],
    highs: &[f64],
    lows: &[f64],
    closes: &[f64],
    atr: &[f64],
    signals: &[i8],
    params: &BacktestParams,
) -> BacktestOutput {
    let n = opens.len();
    let mut curve = vec![params.initial_equity; n];
    if n == 0 {
        return BacktestOutput { trades: Vec::new(), equity_curve: curve };
    }

    let slip = params.slippage_pct.max(0.0);
    let fee = params.fee_pct.max(0.0);
    let mut equity = params.initial_equity;
    let mut filled_until = 0usize;
    let mut trades: Vec<Trade> = Vec::new();

    let mut i = 0usize;
    while i + 1 < n {
        if equity <= 0.0 {
            break;
        }
        let sig = signals.get(i).copied().unwrap_or(0);
        if sig == 0 {
            i += 1;
            continue;
        }
        let atr_signal = atr.get(i).copied().unwrap_or(f64::NAN);
        if !is_valid(atr_signal) || atr_signal <= 0.0 {
            i += 1;
            continue;
        }
        let entry_index = i + 1;
        if !is_valid(opens[entry_index]) || !is_valid(highs[entry_index]) || !is_valid(lows[entry_index]) || !is_valid(closes[entry_index]) {
            i += 1;
            continue;
        }
        let direction: i8 = if sig > 0 { 1 } else { -1 };
        let entry_price = if direction > 0 {
            opens[entry_index] * (1.0 + slip)
        } else {
            opens[entry_index] * (1.0 - slip)
        };
        let stop_distance = params.stop_atr_mult * atr_signal;
        if !(stop_distance > 0.0) || !is_valid(stop_distance) {
            i += 1;
            continue;
        }
        let (stop, target) = if direction > 0 {
            (entry_price - stop_distance, entry_price + params.target_r_mult * stop_distance)
        } else {
            (entry_price + stop_distance, entry_price - params.target_r_mult * stop_distance)
        };
        let size = equity * params.risk_per_trade / stop_distance;
        if !(size > 0.0) || !is_valid(size) {
            i += 1;
            continue;
        }
        let entry_fee = entry_price * size * fee;

        // Locate the exit bar and raw (pre-slippage) fill price.
        let mut exit_index = n - 1;
        let mut raw_exit = closes[n - 1];
        let mut exit_code = EXIT_EOD;
        let mut resolved = false;

        for j in entry_index..n {
            if !is_valid(highs[j]) || !is_valid(lows[j]) {
                continue;
            }
            let open_j = if is_valid(opens[j]) { opens[j] } else { closes[j] };

            // 1) Protective stop first (conservative when both levels trade).
            if direction > 0 {
                if is_valid(open_j) && open_j <= stop {
                    exit_index = j;
                    raw_exit = open_j;
                    exit_code = EXIT_STOP;
                    resolved = true;
                    break;
                }
                if lows[j] <= stop {
                    exit_index = j;
                    raw_exit = stop;
                    exit_code = EXIT_STOP;
                    resolved = true;
                    break;
                }
                if is_valid(open_j) && open_j >= target {
                    exit_index = j;
                    raw_exit = open_j;
                    exit_code = EXIT_TARGET;
                    resolved = true;
                    break;
                }
                if highs[j] >= target {
                    exit_index = j;
                    raw_exit = target;
                    exit_code = EXIT_TARGET;
                    resolved = true;
                    break;
                }
            } else {
                if is_valid(open_j) && open_j >= stop {
                    exit_index = j;
                    raw_exit = open_j;
                    exit_code = EXIT_STOP;
                    resolved = true;
                    break;
                }
                if highs[j] >= stop {
                    exit_index = j;
                    raw_exit = stop;
                    exit_code = EXIT_STOP;
                    resolved = true;
                    break;
                }
                if is_valid(open_j) && open_j <= target {
                    exit_index = j;
                    raw_exit = open_j;
                    exit_code = EXIT_TARGET;
                    resolved = true;
                    break;
                }
                if lows[j] <= target {
                    exit_index = j;
                    raw_exit = target;
                    exit_code = EXIT_TARGET;
                    resolved = true;
                    break;
                }
            }

            // 2) Time stop: close at market after max_bars_in_trade bars.
            if j.saturating_sub(entry_index) >= params.max_bars_in_trade {
                exit_index = j;
                raw_exit = closes[j];
                exit_code = EXIT_TIMEOUT;
                resolved = true;
                break;
            }

            // 3) Opposite signal closes and reverses at the next open.
            let next_sig = signals.get(j).copied().unwrap_or(0);
            if next_sig != 0 && (next_sig > 0) != (direction > 0) && j + 1 < n {
                if is_valid(opens[j + 1]) {
                    exit_index = j + 1;
                    raw_exit = opens[j + 1];
                    exit_code = EXIT_SIGNAL_FLIP;
                    resolved = true;
                    break;
                }
            }
        }

        if !resolved {
            // Ran out of data: close at the final bar's close.
            exit_index = n - 1;
            raw_exit = closes[n - 1];
            exit_code = EXIT_EOD;
        }
        if !is_valid(raw_exit) {
            raw_exit = entry_price;
        }
        let exit_price = exit_fill(raw_exit, direction, slip);
        let exit_fee = exit_price * size * fee;
        let gross = direction as f64 * (exit_price - entry_price) * size;
        let pnl = gross - entry_fee - exit_fee;
        let r_multiple = if stop_distance * size > 0.0 {
            pnl / (stop_distance * size)
        } else {
            0.0
        };

        // Fill the equity curve for bars before the entry with the current equity.
        if entry_index > filled_until {
            for v in curve.iter_mut().take(entry_index).skip(filled_until) {
                *v = equity;
            }
        }
        // Mark-to-market while the position is open, realised PnL on exit.
        let equity_before = equity;
        for j in entry_index..exit_index {
            curve[j] = if is_valid(closes[j]) {
                equity_before + direction as f64 * (closes[j] - entry_price) * size
            } else {
                equity_before
            };
        }
        equity = equity_before + pnl;
        curve[exit_index] = equity;
        filled_until = exit_index + 1;

        trades.push(Trade {
            entry_index,
            exit_index,
            direction,
            entry_price,
            exit_price,
            stop,
            target,
            size,
            pnl,
            r_multiple,
            bars_held: exit_index - entry_index,
            exit_code,
        });

        // Resume scanning at the bar after the exit, except for a reversal
        // where the opposite signal sat on the bar before the exit fill.
        i = if exit_code == EXIT_SIGNAL_FLIP && exit_index > 0 {
            exit_index - 1
        } else {
            exit_index
        };
    }

    for v in curve.iter_mut().skip(filled_until) {
        *v = equity;
    }
    BacktestOutput { trades, equity_curve: curve }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn params() -> BacktestParams {
        BacktestParams {
            initial_equity: 10_000.0,
            risk_per_trade: 0.01,
            fee_pct: 0.0,
            slippage_pct: 0.0,
            stop_atr_mult: 1.0,
            target_r_mult: 2.0,
            max_bars_in_trade: 10,
        }
    }

    #[test]
    fn long_target_full_accounting() {
        let opens = vec![100.0, 100.0, 100.5, 102.0, 102.1];
        let highs = vec![101.0, 101.0, 102.5, 102.2, 102.3];
        let lows = vec![99.0, 99.5, 100.0, 101.5, 101.9];
        let closes = vec![100.0, 100.5, 102.0, 102.1, 102.2];
        let atr = vec![1.0; 5];
        let signals = vec![1, 0, 0, 0, 0];
        let out = run_backtest(&opens, &highs, &lows, &closes, &atr, &signals, &params());
        assert_eq!(out.trades.len(), 1);
        let t = &out.trades[0];
        assert_eq!(t.entry_index, 1);
        assert_eq!(t.exit_index, 2);
        assert_eq!(t.direction, 1);
        assert!((t.entry_price - 100.0).abs() < 1e-12);
        assert!((t.exit_price - 102.0).abs() < 1e-12);
        assert!((t.stop - 99.0).abs() < 1e-12);
        assert!((t.target - 102.0).abs() < 1e-12);
        assert!((t.size - 100.0).abs() < 1e-12);
        assert!((t.pnl - 200.0).abs() < 1e-9);
        assert!((t.r_multiple - 2.0).abs() < 1e-12);
        assert_eq!(t.exit_code, EXIT_TARGET);
        assert_eq!(t.bars_held, 1);
        assert!((out.equity_curve[0] - 10_000.0).abs() < 1e-12);
        assert!((out.equity_curve[1] - 10_050.0).abs() < 1e-12);
        assert!((out.equity_curve[2] - 10_200.0).abs() < 1e-9);
        assert!((out.equity_curve[4] - 10_200.0).abs() < 1e-9);
        assert!((out.net_pnl() - 200.0).abs() < 1e-9);
    }

    #[test]
    fn stop_checked_before_target_and_gap_fill() {
        let opens = vec![100.0, 100.0, 100.2, 97.5, 98.0];
        let highs = vec![100.5, 100.5, 103.0, 98.5, 98.2];
        let lows = vec![99.5, 99.5, 98.0, 97.0, 97.8];
        let closes = vec![100.0, 100.2, 102.5, 98.0, 98.1];
        let atr = vec![1.0; 5];
        let signals = vec![1, 0, 0, 0, 0];
        let out = run_backtest(&opens, &highs, &lows, &closes, &atr, &signals, &params());
        let t = &out.trades[0];
        // Bar 2 touches both stop (99) and target (102): stop wins.
        assert_eq!(t.exit_code, EXIT_STOP);
        assert!((t.exit_price - 99.0).abs() < 1e-12);
        assert!((t.pnl + 100.0).abs() < 1e-9);
        assert!((out.equity_curve[2] - 9_900.0).abs() < 1e-9);

        // Gap below the stop fills at the open (97.5), not the stop level.
        let opens2 = vec![100.0, 100.0, 97.5, 98.0];
        let highs2 = vec![100.5, 100.5, 98.5, 98.2];
        let lows2 = vec![99.5, 99.5, 97.0, 97.8];
        let closes2 = vec![100.0, 100.1, 98.0, 98.1];
        let atr2 = vec![1.0; 4];
        let sig2 = vec![1, 0, 0, 0];
        let out2 = run_backtest(&opens2, &highs2, &lows2, &closes2, &atr2, &sig2, &params());
        let t2 = &out2.trades[0];
        assert_eq!(t2.exit_code, EXIT_STOP);
        assert!((t2.exit_price - 97.5).abs() < 1e-12);
        assert!((t2.pnl + 250.0).abs() < 1e-9);
        assert!((t2.r_multiple + 2.5).abs() < 1e-12);
    }

    #[test]
    fn short_target_hit() {
        let opens = vec![100.0, 100.0, 99.8, 97.8];
        let highs = vec![100.5, 100.5, 100.0, 98.0];
        let lows = vec![99.5, 99.5, 97.5, 97.5];
        let closes = vec![100.0, 99.8, 97.8, 97.7];
        let atr = vec![1.0; 4];
        let signals = vec![-1, 0, 0, 0];
        let out = run_backtest(&opens, &highs, &lows, &closes, &atr, &signals, &params());
        let t = &out.trades[0];
        assert_eq!(t.direction, -1);
        assert!((t.stop - 101.0).abs() < 1e-12);
        assert!((t.target - 98.0).abs() < 1e-12);
        assert_eq!(t.exit_code, EXIT_TARGET);
        assert!((t.exit_price - 98.0).abs() < 1e-12);
        assert!((t.pnl - 200.0).abs() < 1e-9);
    }

    #[test]
    fn fees_and_slippage_both_sides() {
        let opens = vec![100.0, 100.0, 100.2, 102.0];
        let highs = vec![100.5, 100.5, 103.0, 102.2];
        let lows = vec![99.5, 99.5, 100.0, 101.8];
        let closes = vec![100.0, 100.2, 102.0, 102.0];
        let atr = vec![1.0; 4];
        let signals = vec![1, 0, 0, 0];
        let p = BacktestParams { fee_pct: 0.001, slippage_pct: 0.001, ..params() };
        let out = run_backtest(&opens, &highs, &lows, &closes, &atr, &signals, &p);
        let t = &out.trades[0];
        let entry = 100.0 * 1.001;
        let target_raw = entry + 2.0;
        let exit = target_raw * 0.999;
        let size = 100.0; // 10_000 * 1% / 1 ATR
        let fees = entry * size * 0.001 + exit * size * 0.001;
        let pnl = (exit - entry) * size - fees;
        assert!((t.entry_price - entry).abs() < 1e-9);
        assert!((t.exit_price - exit).abs() < 1e-9);
        assert!((t.size - size).abs() < 1e-9);
        assert!((t.pnl - pnl).abs() < 1e-9);
        assert!((out.final_equity(10_000.0) - (10_000.0 + pnl)).abs() < 1e-9);
    }

    #[test]
    fn timeout_and_eod_exits() {
        let opens = vec![100.0, 100.1, 100.2, 100.2, 100.1];
        let highs = vec![100.4, 100.5, 100.6, 100.5, 100.4];
        let lows = vec![99.6, 99.7, 99.8, 99.8, 99.7];
        let closes = vec![100.1, 100.2, 100.2, 100.1, 100.0];
        let atr = vec![1.0; 5];
        let signals = vec![1, 0, 0, 0, 0];
        let p = BacktestParams { max_bars_in_trade: 2, ..params() };
        let out = run_backtest(&opens, &highs, &lows, &closes, &atr, &signals, &p);
        let t = &out.trades[0];
        assert_eq!(t.entry_index, 1);
        assert_eq!(t.exit_index, 3);
        assert_eq!(t.exit_code, EXIT_TIMEOUT);
        assert_eq!(t.bars_held, 2);
        assert!((t.exit_price - 100.1).abs() < 1e-12);

        let p2 = BacktestParams { max_bars_in_trade: 50, ..params() };
        let out2 = run_backtest(&opens, &highs, &lows, &closes, &atr, &signals, &p2);
        let t2 = &out2.trades[0];
        assert_eq!(t2.exit_code, EXIT_EOD);
        assert_eq!(t2.exit_index, 4);
        assert!((t2.exit_price - 100.0).abs() < 1e-12);
    }

    #[test]
    fn signal_flip_closes_and_reverses() {
        let opens = vec![100.0, 100.0, 100.1, 100.6, 100.3, 100.0];
        let highs = vec![100.5, 100.5, 100.5, 100.8, 100.5, 100.2];
        let lows = vec![99.5, 99.95, 100.0, 100.2, 99.9, 99.7];
        let closes = vec![100.0, 100.1, 100.4, 100.3, 100.0, 99.8];
        // Wide stops (2 ATR) so neither position touches a level before the flip.
        let atr = vec![1.0; 6];
        let signals = vec![1, 0, -1, 0, 0, 0];
        let p = BacktestParams { stop_atr_mult: 2.0, max_bars_in_trade: 50, ..params() };
        let out = run_backtest(&opens, &highs, &lows, &closes, &atr, &signals, &p);
        assert_eq!(out.trades.len(), 2);
        let first = &out.trades[0];
        assert_eq!(first.direction, 1);
        assert_eq!(first.exit_code, EXIT_SIGNAL_FLIP);
        assert_eq!(first.entry_index, 1);
        assert_eq!(first.exit_index, 3);
        assert!((first.exit_price - 100.6).abs() < 1e-12);
        let second = &out.trades[1];
        assert_eq!(second.direction, -1);
        assert_eq!(second.entry_index, 3);
        assert_eq!(second.exit_code, EXIT_EOD);
        assert_eq!(second.exit_index, 5);
    }

    #[test]
    fn empty_and_no_signal_runs_are_flat() {
        let out = run_backtest(&[], &[], &[], &[], &[], &[], &params());
        assert!(out.trades.is_empty() && out.equity_curve.is_empty());
        let opens = vec![100.0; 5];
        let atr = vec![1.0; 5];
        let zeros = vec![0i8; 5];
        let flat = run_backtest(&opens, &opens, &opens, &opens, &atr, &zeros, &params());
        assert!(flat.trades.is_empty());
        assert!(flat.equity_curve.iter().all(|&v| (v - 10_000.0).abs() < 1e-12));
    }

    #[test]
    fn missing_atr_skips_entry() {
        let opens = vec![100.0, 100.0, 100.5, 102.0];
        let highs = vec![101.0, 101.0, 102.5, 102.2];
        let lows = vec![99.0, 99.5, 100.0, 101.5];
        let closes = vec![100.0, 100.5, 102.0, 102.1];
        let atr = vec![f64::NAN, 1.0, 1.0, 1.0];
        let signals = vec![1, 0, 0, 0];
        let out = run_backtest(&opens, &highs, &lows, &closes, &atr, &signals, &params());
        assert!(out.trades.is_empty());
        assert!(out.equity_curve.iter().all(|&v| (v - 10_000.0).abs() < 1e-12));
    }
}
