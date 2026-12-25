//! Dependency-free micro-benchmarks for the native hot paths.
//!
//! Run with: `cargo bench --no-default-features --manifest-path rust/Cargo.toml`

use std::hint::black_box;
use std::time::Instant;

use htf_native::backtest_engine::{run_backtest, BacktestParams};
use htf_native::indicators::{atr, detect_fvg, detect_swings, ema};

fn synthetic(n: usize) -> (Vec<f64>, Vec<f64>, Vec<f64>, Vec<f64>) {
    let mut opens = Vec::with_capacity(n);
    let mut highs = Vec::with_capacity(n);
    let mut lows = Vec::with_capacity(n);
    let mut closes = Vec::with_capacity(n);
    let mut price = 100.0_f64;
    for i in 0..n {
        let wave = ((i as f64) * 0.137).sin() * 0.8 + ((i as f64) * 0.031).cos() * 0.4;
        let drift = if i % 97 < 60 { 0.02 } else { -0.015 };
        price = (price + wave * 0.25 + drift).max(1.0);
        let open = price - wave * 0.1;
        let close = price;
        let high = open.max(close) + 0.35 + (i % 5) as f64 * 0.02;
        let low = open.min(close) - 0.35 - (i % 3) as f64 * 0.02;
        opens.push(open);
        highs.push(high);
        lows.push(low);
        closes.push(close);
    }
    (opens, highs, lows, closes)
}

fn bench<F: FnMut()>(name: &str, iterations: usize, mut f: F) {
    // Warm-up keeps allocator noise out of the reported number.
    f();
    let start = Instant::now();
    for _ in 0..iterations {
        f();
    }
    let elapsed = start.elapsed();
    let per_iter = elapsed.as_secs_f64() * 1e6 / iterations as f64;
    println!("{name:<28} {per_iter:>12.1} us/op  ({iterations} iterations)");
}

fn main() {
    for &n in &[10_000usize, 100_000, 1_000_000] {
        println!("--- n = {n} bars ---");
        let (opens, highs, lows, closes) = synthetic(n);
        let atr_values = atr(&highs, &lows, &closes, 14);
        let signals: Vec<i8> = (0..n)
            .map(|i| match i % 500 {
                50 => 1,
                300 => -1,
                _ => 0,
            })
            .collect();

        bench("detect_swings(lb=5)", 5, || {
            black_box(detect_swings(black_box(&highs), black_box(&lows), 5));
        });
        bench("detect_fvg(0.05%)", 5, || {
            black_box(detect_fvg(black_box(&highs), black_box(&lows), 0.05));
        });
        bench("ema(20)", 10, || {
            black_box(ema(black_box(&closes), 20));
        });
        bench("atr(14)", 10, || {
            black_box(atr(black_box(&highs), black_box(&lows), black_box(&closes), 14));
        });
        let params = BacktestParams::default();
        bench("run_backtest", 5, || {
            black_box(run_backtest(
                black_box(&opens),
                black_box(&highs),
                black_box(&lows),
                black_box(&closes),
                black_box(&atr_values),
                black_box(&signals),
                &params,
            ));
        });
    }
}
