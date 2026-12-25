//! Small numeric helpers shared by the native indicators and backtester.

/// Crate version exposed through `htf_native.__version__`.
pub const VERSION: &str = "1.0.0";

/// True when `v` is a finite number (NaN and +/-inf are treated as missing).
#[inline]
pub fn is_valid(v: f64) -> bool {
    v.is_finite()
}

/// Clamp `v` into `[lo, hi]`.
#[inline]
pub fn clamp(v: f64, lo: f64, hi: f64) -> f64 {
    if v < lo {
        lo
    } else if v > hi {
        hi
    } else {
        v
    }
}

/// Simple moving average with `min_periods = window` (NaN before warm-up).
pub fn sma(values: &[f64], window: usize) -> Vec<f64> {
    let n = values.len();
    let mut out = vec![f64::NAN; n];
    if window == 0 || n < window {
        return out;
    }
    let mut sum = 0.0;
    let mut bad = 0usize;
    for i in 0..n {
        let v = values[i];
        if is_valid(v) {
            sum += v;
        } else {
            bad += 1;
        }
        if i >= window {
            let old = values[i - window];
            if is_valid(old) {
                sum -= old;
            } else {
                bad -= 1;
            }
        }
        if i + 1 >= window && bad == 0 {
            out[i] = sum / window as f64;
        }
    }
    out
}

/// Rolling maximum over a trailing window (inclusive of the current bar).
pub fn rolling_max(values: &[f64], window: usize) -> Vec<f64> {
    let n = values.len();
    let mut out = vec![f64::NAN; n];
    if window == 0 {
        return out;
    }
    for i in 0..n {
        let start = (i + 1).saturating_sub(window);
        let mut best = f64::NEG_INFINITY;
        for &v in &values[start..=i] {
            if v > best {
                best = v;
            }
        }
        out[i] = best;
    }
    out
}

/// Rolling minimum over a trailing window (inclusive of the current bar).
pub fn rolling_min(values: &[f64], window: usize) -> Vec<f64> {
    let n = values.len();
    let mut out = vec![f64::NAN; n];
    if window == 0 {
        return out;
    }
    for i in 0..n {
        let start = (i + 1).saturating_sub(window);
        let mut best = f64::INFINITY;
        for &v in &values[start..=i] {
            if v < best {
                best = v;
            }
        }
        out[i] = best;
    }
    out
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn clamp_works() {
        assert_eq!(clamp(-2.0, 0.0, 1.0), 0.0);
        assert_eq!(clamp(2.0, 0.0, 1.0), 1.0);
        assert_eq!(clamp(0.5, 0.0, 1.0), 0.5);
    }

    #[test]
    fn sma_matches_manual() {
        let v = [1.0, 2.0, 3.0, 4.0, 5.0];
        let out = sma(&v, 3);
        assert!(out[0].is_nan() && out[1].is_nan());
        assert!((out[2] - 2.0).abs() < 1e-12);
        assert!((out[3] - 3.0).abs() < 1e-12);
        assert!((out[4] - 4.0).abs() < 1e-12);
    }

    #[test]
    fn rolling_extremes_are_trailing() {
        let v = [5.0, 1.0, 4.0, 2.0, 3.0];
        assert_eq!(rolling_max(&v, 2), vec![5.0, 5.0, 4.0, 4.0, 3.0]);
        assert_eq!(rolling_min(&v, 2), vec![5.0, 1.0, 1.0, 2.0, 2.0]);
    }
}
