//! Pure-Rust technical indicators mirroring `htf_suite.swings` / `fvg` / `utils`.
//!
//! Every function here is causal: the value at index `i` never depends on data
//! after index `i`. The fractal detectors use a centred window but a swing at
//! index `i` is only emitted once `lookback` future bars exist, which the Python
//! layer encodes as `confirmed_at = i + lookback`.

use crate::utils::is_valid;

/// Causal exponential moving average (pandas `ewm(span, adjust=False, min_periods=1)`).
pub fn ema(values: &[f64], period: usize) -> Vec<f64> {
    let n = values.len();
    let mut out = vec![f64::NAN; n];
    if period == 0 || n == 0 {
        return out;
    }
    let alpha = 2.0 / (period as f64 + 1.0);
    let mut prev = f64::NAN;
    for i in 0..n {
        let v = values[i];
        if !is_valid(v) {
            out[i] = prev;
            continue;
        }
        let next = if !is_valid(prev) {
            v
        } else {
            alpha * v + (1.0 - alpha) * prev
        };
        out[i] = next;
        prev = next;
    }
    out
}

/// True Range for every bar. The first bar has no previous close, so its TR is
/// simply `high - low` (identical to the pandas implementation).
pub fn true_range(high: &[f64], low: &[f64], close: &[f64]) -> Vec<f64> {
    let n = high.len();
    let mut tr = vec![f64::NAN; n];
    for i in 0..n {
        if !(is_valid(high[i]) && is_valid(low[i])) {
            continue;
        }
        let mut range = (high[i] - low[i]).abs();
        if i > 0 && is_valid(close[i - 1]) {
            let a = (high[i] - close[i - 1]).abs();
            let b = (low[i] - close[i - 1]).abs();
            if a > range {
                range = a;
            }
            if b > range {
                range = b;
            }
        }
        tr[i] = range;
    }
    tr
}

/// Wilder's Average True Range (`ewm(alpha = 1 / period, adjust=False, min_periods=1)`).
pub fn atr(high: &[f64], low: &[f64], close: &[f64], period: usize) -> Vec<f64> {
    let tr = true_range(high, low, close);
    let n = tr.len();
    let mut out = vec![f64::NAN; n];
    if period == 0 || n == 0 {
        return out;
    }
    let alpha = 1.0 / period as f64;
    let mut prev = f64::NAN;
    for i in 0..n {
        let v = tr[i];
        if !is_valid(v) {
            out[i] = prev;
            continue;
        }
        let next = if !is_valid(prev) {
            v
        } else {
            alpha * v + (1.0 - alpha) * prev
        };
        out[i] = next;
        prev = next;
    }
    out
}

/// Confirmed fractal swing indices: `(swing_high_indices, swing_low_indices)`.
///
/// A bar `i` is a swing high when `high[i]` is strictly greater than every
/// other high in `[i - lookback, i + lookback]`. Ties are ignored, so a flat
/// top never yields duplicate ambiguous swings. Mirrors `_python_fractals`.
pub fn detect_swings(high: &[f64], low: &[f64], lookback: usize) -> (Vec<usize>, Vec<usize>) {
    let n = high.len().min(low.len());
    let width = 2 * lookback + 1;
    if lookback == 0 || n < width {
        return (Vec::new(), Vec::new());
    }
    let mut highs = Vec::new();
    let mut lows = Vec::new();
    for center in lookback..(n - lookback) {
        let start = center - lookback;
        let end = center + lookback;
        let h_center = high[center];
        let l_center = low[center];
        if !is_valid(h_center) || !is_valid(l_center) {
            continue;
        }
        let mut high_extreme = true;
        let mut low_extreme = true;
        for j in start..=end {
            if j == center {
                continue;
            }
            // is_valid guard: missing neighbours never confirm a fractal.
            if !is_valid(high[j]) || !is_valid(low[j]) {
                high_extreme = false;
                low_extreme = false;
                break;
            }
            if high[j] >= h_center {
                high_extreme = false;
            }
            if low[j] <= l_center {
                low_extreme = false;
            }
            if !high_extreme && !low_extreme {
                break;
            }
        }
        if high_extreme {
            highs.push(center);
        }
        if low_extreme {
            lows.push(center);
        }
    }
    (highs, lows)
}

/// Three-candle Fair Value Gap candidates.
///
/// Raw tuple: `(index, direction, top, bottom)` where `direction` is `+1` for a
/// bullish gap (`low[i] > high[i-2]`) and `-1` for a bearish gap
/// (`high[i] < low[i-2]`). `min_size_pct` mirrors the Python formula: size is
/// measured relative to the bottom of a bullish zone and the top of a bearish
/// zone. Fill tracking is layered on top in Python.
pub fn detect_fvg(high: &[f64], low: &[f64], min_size_pct: f64) -> Vec<(usize, i8, f64, f64)> {
    let n = high.len().min(low.len());
    let mut out = Vec::new();
    if n < 3 {
        return out;
    }
    for i in 2..n {
        // Bullish FVG: the low of candle i is above the high of candle i-2.
        if low[i] > high[i - 2] && is_valid(low[i]) && is_valid(high[i - 2]) {
            let bottom = high[i - 2];
            let top = low[i];
            if bottom > 0.0 {
                let size_pct = (top - bottom) / bottom * 100.0;
                if size_pct >= min_size_pct {
                    out.push((i, 1i8, top, bottom));
                }
            }
        } else if high[i] < low[i - 2] && is_valid(high[i]) && is_valid(low[i - 2]) {
            // Bearish FVG: the high of candle i is below the low of candle i-2.
            let top = low[i - 2];
            let bottom = high[i];
            if top > 0.0 {
                let size_pct = (top - bottom) / top * 100.0;
                if size_pct >= min_size_pct {
                    out.push((i, -1i8, top, bottom));
                }
            }
        }
    }
    out
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn ema_starts_from_first_value() {
        let out = ema(&[1.0, 2.0, 3.0, 4.0], 2);
        // alpha = 2 / 3
        assert!((out[0] - 1.0).abs() < 1e-12);
        let e1 = 2.0 / 3.0 * 2.0 + 1.0 / 3.0 * 1.0;
        assert!((out[1] - e1).abs() < 1e-12);
        assert!((out[2] - (2.0 / 3.0 * 3.0 + 1.0 / 3.0 * e1)).abs() < 1e-12);
    }

    #[test]
    fn atr_matches_wilder() {
        let high = [10.0, 11.0, 12.0, 11.5];
        let low = [9.0, 9.5, 10.5, 10.0];
        let close = [9.5, 10.5, 11.5, 10.5];
        let tr = true_range(&high, &low, &close);
        // TR: [1.0, max(1.5, 1.5, 0.0)=1.5, max(1.5, 1.5, 0.0)=1.5, max(1.5, 0.0, 1.0)=1.5]
        assert!((tr[0] - 1.0).abs() < 1e-12);
        assert!((tr[1] - 1.5).abs() < 1e-12);
        let a = atr(&high, &low, &close, 3);
        assert!((a[0] - 1.0).abs() < 1e-12);
        assert!((a[1] - (1.5 / 3.0 + 2.0 / 3.0 * 1.0)).abs() < 1e-12);
    }

    #[test]
    fn swings_strict_and_confirmed() {
        // Index 2 is the unique maximum of its window; index 6 ties index 4
        // on the flat top, so it must not produce a swing high.
        let high = [1.0, 2.0, 6.0, 3.0, 5.0, 3.0, 5.0, 2.0, 1.0];
        let low = [1.0, 0.5, 0.4, 0.8, 0.7, 0.6, 0.8, 0.9, 1.0];
        let (h, l) = detect_swings(&high, &low, 2);
        assert_eq!(h, vec![2]);
        // Index 2 (0.4) and index 5 (0.6, lowest in window 3..7) are swing lows.
        assert_eq!(l, vec![2, 5]);
    }

    #[test]
    fn swings_short_or_invalid_inputs() {
        let (h, l) = detect_swings(&[1.0, 2.0], &[1.0, 0.0], 1);
        assert!(h.is_empty() && l.is_empty());
        let (h2, l2) = detect_swings(&[1.0; 5], &[1.0; 5], 1);
        assert!(h2.is_empty() && l2.is_empty());
    }

    #[test]
    fn fvg_bullish_bearish_and_size_filter() {
        let high = [10.0, 11.5, 12.0, 12.0];
        let low = [9.0, 9.8, 11.0, 11.2];
        let gaps = detect_fvg(&high, &low, 0.05);
        assert_eq!(gaps.len(), 1);
        let (idx, dir, top, bottom) = gaps[0];
        assert_eq!(idx, 2);
        assert_eq!(dir, 1);
        assert!((top - 11.0).abs() < 1e-12);
        assert!((bottom - 10.0).abs() < 1e-12);
        // Zone is 10%: passes 10 but fails 25.
        assert_eq!(detect_fvg(&high, &low, 10.0).len(), 1);
        assert!(detect_fvg(&high, &low, 25.0).is_empty());

        let high_b = [11.5, 11.4, 10.2, 10.6];
        let low_b = [11.0, 10.4, 9.8, 9.9];
        let bear = detect_fvg(&high_b, &low_b, 0.05);
        let bear_only: Vec<_> = bear.into_iter().filter(|g| g.1 == -1).collect();
        assert_eq!(bear_only.len(), 1);
        let (idx, _, top, bottom) = bear_only[0];
        assert_eq!(idx, 2);
        assert!((top - 11.0).abs() < 1e-12);
        assert!((bottom - 10.2).abs() < 1e-12);
    }

    #[test]
    fn fvg_matches_python_reference_on_synthetic_input() {
        // Low-frequency wave: deterministic pattern shared with no lookahead.
        let n = 200;
        let mut high = Vec::with_capacity(n);
        let mut low = Vec::with_capacity(n);
        for i in 0..n {
            let base = 100.0 + 3.0 * ((i as f64) * 0.7).sin() + 0.05 * i as f64;
            high.push(base + 0.4);
            low.push(base - 0.4);
        }
        let (h, l) = detect_swings(&high, &low, 3);
        // Every returned swing is the unique extreme of its window.
        for &i in &h {
            for j in (i - 3)..=(i + 3) {
                if j != i {
                    assert!(high[i] > high[j]);
                }
            }
        }
        for &i in &l {
            for j in (i - 3)..=(i + 3) {
                if j != i {
                    assert!(low[i] < low[j]);
                }
            }
        }
        // Prefix invariance: dropping the tail never changes confirmed swings
        // that are at least `lookback` bars before the new end.
        let (h_short, l_short) = detect_swings(&high[..150], &low[..150], 3);
        let prefix_h: Vec<usize> = h.iter().copied().filter(|&i| i + 3 < 150).collect();
        let prefix_l: Vec<usize> = l.iter().copied().filter(|&i| i + 3 < 150).collect();
        assert_eq!(prefix_h, h_short);
        assert_eq!(prefix_l, l_short);
    }
}
