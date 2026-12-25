// HTF confluence engine for the C++ grid-search backend.
//
// Mirrors the Python reference pipeline (`htf_suite.pipeline`): causal HTF
// resampling by `available_at = bucket_start + htf_interval`, confirmed fractal
// swings, BOS/CHoCH structure, order blocks, FVGs, liquidity pools & sweeps,
// dealing-range premium/discount, nine-factor weighted confluence scoring,
// cooldown-gated signal generation, and the ATR backtest.
#pragma once

#include <map>
#include <string>
#include <vector>

#include "backtest.hpp"
#include "indicators.hpp"
#include "json.hpp"

namespace htf {

struct GridConfig {
    std::string ltf = "15min";
    std::string htf = "4h";

    int swing_lookback = 5;
    int swing_max_age = 500;

    int ob_lookback = 10;
    bool ob_require_break = true;
    int ob_max_age = 300;

    double fvg_min_size_pct = 0.05;
    int fvg_max_age = 200;

    double liquidity_tolerance_pct = 0.10;
    int liquidity_min_touches = 2;
    int sweep_lookback = 30;

    int dealing_range_lookback = 80;

    double confluence_threshold = 0.55;
    std::map<std::string, double> factor_weights;

    int atr_period = 14;
    double stop_atr_mult = 1.5;
    double target_r_mult = 2.0;
    int max_bars_in_trade = 40;
    int cooldown_bars = 5;

    double initial_equity = 10000.0;
    double risk_per_trade = 0.01;
    double fee_pct = 0.0004;
    double slippage_pct = 0.0002;

    GridConfig();
    void validate() const;
    static GridConfig from_json(const json::Value& obj);
    /// Apply a config field override. Returns false when `key` is unknown.
    bool apply_override(const std::string& key, const json::Value& value);
};

struct PipelineOutput {
    BacktestResult backtest;
    Stats stats;
    int n_bars = 0;
    int n_htf_bars = 0;
    int n_signals = 0;
    int n_structure_events = 0;
    int n_order_blocks = 0;
    int n_fvgs = 0;
    int n_liquidity_levels = 0;
    int n_sweeps = 0;
};

/// Parse timeframe strings such as `15min`, `4h`, `1d`, `1w` into seconds.
/// `1MS` / `1mo` is treated as 30 days for bucketing.
double timeframe_seconds(const std::string& timeframe);

/// Parse `YYYY-MM-DD HH:MM:SS` (or with `T`) into UTC epoch seconds.
long long parse_timestamp(const std::string& text);

/// Load a CSV with columns `timestamp,open,high,low,close,volume` (extra columns
/// are ignored, malformed rows are dropped, rows are sorted and deduplicated).
std::vector<Candle> load_csv(const std::string& path);

/// Run the full engine on OHLCV candles (LTF bars) with the given configuration.
PipelineOutput run_cpp_pipeline(const std::vector<Candle>& candles, const GridConfig& cfg);

/// Serialize statistics / summary to JSON objects.
json::Value stats_to_json(const Stats& stats);
json::Value summary_to_json(const PipelineOutput& out);

/// Extract a rankable metric from `Stats`; returns NaN for unknown names.
double metric_from_stats(const Stats& stats, const std::string& metric);

}  // namespace htf
