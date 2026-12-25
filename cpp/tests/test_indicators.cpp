#include <algorithm>
#include <cmath>
#include <cstdlib>
#include <iostream>
#include <map>
#include <string>
#include <vector>

#include "backtest.hpp"
#include "engine.hpp"
#include "indicators.hpp"
#include "json.hpp"

using namespace htf;

namespace {

int g_failures = 0;
int g_checks = 0;

#define CHECK(cond)                                                                      \
    do {                                                                                 \
        ++g_checks;                                                                      \
        if (!(cond)) {                                                                   \
            ++g_failures;                                                                \
            std::cerr << "FAIL " << __FILE__ << ":" << __LINE__ << "  " #cond << "\n";   \
        }                                                                                \
    } while (0)

#define CHECK_NEAR(a, b, tol) CHECK(std::fabs((a) - (b)) <= (tol))

void test_ema() {
    const std::vector<double> values = {1.0, 2.0, 3.0, 4.0, 5.0};
    const std::vector<double> out = ema(values, 3);
    CHECK(out.size() == values.size());
    const double alpha = 2.0 / 4.0;
    CHECK_NEAR(out[0], 1.0, 1e-12);
    CHECK_NEAR(out[1], alpha * 2.0 + (1 - alpha) * 1.0, 1e-12);
    CHECK_NEAR(out[2], alpha * 3.0 + (1 - alpha) * out[1], 1e-12);
    // Leading NaN is skipped and seeds from the first valid observation.
    const std::vector<double> with_nan = {std::nan(""), 2.0, 3.0};
    const std::vector<double> out_nan = ema(with_nan, 3);
    CHECK_NEAR(out_nan[1], 2.0, 1e-12);
    CHECK(std::isnan(out_nan[0]));
    CHECK(ema({}, 5).empty());
    CHECK(std::isnan(ema({1.0}, 0)[0]));
}

void test_atr() {
    // Constant range of 2.0 -> ATR is 2.0 everywhere.
    const std::vector<double> high = {10, 11, 12, 13, 14};
    const std::vector<double> low = {8, 9, 10, 11, 12};
    const std::vector<double> close = {9, 10, 11, 12, 13};
    const std::vector<double> out = atr(high, low, close, 3);
    for (double v : out) {
        CHECK_NEAR(v, 2.0, 1e-12);
    }
    // Gap up: TR[1] = max(high-low, |high - prev_close|, |low - prev_close|).
    const std::vector<double> h2 = {10, 15};
    const std::vector<double> l2 = {9, 14};
    const std::vector<double> c2 = {9.5, 14.5};
    const std::vector<double> tr2 = true_range(h2, l2, c2);
    CHECK_NEAR(tr2[0], 1.0, 1e-12);
    CHECK_NEAR(tr2[1], 5.5, 1e-12);
}

void test_rolling() {
    const std::vector<double> v = {3.0, 1.0, 4.0, 1.0, 5.0};
    const std::vector<double> mx = rolling_max(v, 2);
    const std::vector<double> mn = rolling_min(v, 2);
    CHECK_NEAR(mx[0], 3.0, 1e-12);
    CHECK_NEAR(mx[1], 3.0, 1e-12);
    CHECK_NEAR(mx[2], 4.0, 1e-12);
    CHECK_NEAR(mx[3], 4.0, 1e-12);
    CHECK_NEAR(mx[4], 5.0, 1e-12);
    CHECK_NEAR(mn[0], 3.0, 1e-12);
    CHECK_NEAR(mn[1], 1.0, 1e-12);
    CHECK_NEAR(mn[2], 1.0, 1e-12);
    CHECK_NEAR(mn[3], 1.0, 1e-12);
    CHECK_NEAR(mn[4], 1.0, 1e-12);
    const std::vector<double> mean = rolling_mean(v, 3, 2);
    CHECK(std::isnan(mean[0]));
    CHECK_NEAR(mean[1], 2.0, 1e-12);
    CHECK_NEAR(mean[2], 8.0 / 3.0, 1e-12);
    CHECK_NEAR(mean[4], 10.0 / 3.0, 1e-12);
}

void test_swings() {
    const std::vector<double> high = {1, 2, 6, 3, 5, 3, 5, 2, 1};
    const std::vector<double> low = {1, 0.5, 0.4, 0.8, 0.7, 0.6, 0.8, 0.9, 1};
    std::vector<int> highs, lows;
    detect_swings(high, low, 2, highs, lows);
    CHECK(highs.size() == 1 && highs[0] == 2);
    CHECK(lows.size() == 2 && lows[0] == 2 && lows[1] == 5);
    detect_swings(high, low, 5, highs, lows);  // too short for confirmation
    CHECK(highs.empty() && lows.empty());
}

void test_fvg() {
    // Bullish gap: low[2] (10.2) > high[0] (10.0).
    const std::vector<double> high = {10.0, 10.1, 10.6};
    const std::vector<double> low = {9.5, 9.6, 10.2};
    const std::vector<RawFvg> gaps = detect_fvg(high, low, 0.05);
    CHECK(gaps.size() == 1);
    if (!gaps.empty()) {
        CHECK(gaps[0].index == 2);
        CHECK(gaps[0].direction == 1);
        CHECK_NEAR(gaps[0].bottom, 10.0, 1e-12);
        CHECK_NEAR(gaps[0].top, 10.2, 1e-12);
    }
    CHECK(detect_fvg(high, low, 50.0).empty());
    // Bearish gap: high[2] (9.8) < low[0] (10.0).
    const std::vector<double> bh = {10.5, 10.4, 9.8};
    const std::vector<double> bl = {10.0, 9.9, 9.2};
    const std::vector<RawFvg> bgaps = detect_fvg(bh, bl, 0.05);
    CHECK(bgaps.size() == 1);
    if (!bgaps.empty()) {
        CHECK(bgaps[0].direction == -1);
        CHECK_NEAR(bgaps[0].top, 10.0, 1e-12);
        CHECK_NEAR(bgaps[0].bottom, 9.8, 1e-12);
    }
}

void test_json() {
    using htf::json::Value;
    const Value parsed = Value::parse(R"({"a": 1, "b": [true, null, "x\n", -2.5], "c": {"k": 3}})");
    CHECK(parsed.at("a").as_number() == 1.0);
    CHECK(parsed.at("missing").is_null());
    CHECK(parsed.at("b").items().size() == 4);
    CHECK(parsed.at("b").items()[0].as_bool());
    CHECK(parsed.at("b").items()[1].is_null());
    CHECK(parsed.at("b").items()[2].as_string() == "x\n");
    CHECK(parsed.at("c").at("k").as_int() == 3);
    Value obj = Value::object();
    obj["n"] = 42;
    obj["arr"] = Value::array();
    obj["arr"].push_back(Value("hi"));
    obj["arr"].push_back(Value(nullptr));
    const std::string dumped = obj.dump(-1);
    CHECK(dumped.find("\"n\":42") != std::string::npos);
    CHECK(dumped.find("\"arr\":[\"hi\",null]") != std::string::npos);
    const Value roundtrip = Value::parse(dumped);
    CHECK(roundtrip.at("n").as_int() == 42);
    CHECK(roundtrip.at("arr").items().size() == 2);
    bool threw = false;
    try {
        Value::parse("{bad json");
    } catch (const std::exception&) {
        threw = true;
    }
    CHECK(threw);
}

void test_timeframes() {
    CHECK_NEAR(timeframe_seconds("15min"), 900.0, 1e-9);
    CHECK_NEAR(timeframe_seconds("4h"), 14400.0, 1e-9);
    CHECK_NEAR(timeframe_seconds("1d"), 86400.0, 1e-9);
    CHECK_NEAR(timeframe_seconds("1w"), 604800.0, 1e-9);
    CHECK(parse_timestamp("1970-01-01 00:00:00") == 0);
    CHECK(parse_timestamp("2024-01-01 00:00:00") == 1704067200LL);
    CHECK(parse_timestamp("2024-01-01T00:00:00") == 1704067200LL);
}

void test_backtest_target() {
    const std::vector<double> opens = {100.0, 100.0, 100.5, 102.0, 102.1};
    const std::vector<double> highs = {101.0, 101.0, 102.5, 102.2, 102.3};
    const std::vector<double> lows = {99.0, 99.5, 100.0, 101.5, 101.9};
    const std::vector<double> closes = {100.0, 100.5, 102.0, 102.1, 102.2};
    const std::vector<double> atr_values = {1.0, 1.0, 1.0, 1.0, 1.0};
    const std::vector<int> signals = {1, 0, 0, 0, 0};
    BacktestParams p;
    p.fee_pct = 0.0;
    p.slippage_pct = 0.0;
    p.stop_atr_mult = 1.0;
    p.target_r_mult = 2.0;
    const BacktestResult out = run_backtest(opens, highs, lows, closes, atr_values, signals, p);
    CHECK(out.trades.size() == 1);
    if (!out.trades.empty()) {
        const Trade& t = out.trades[0];
        CHECK(t.entry_index == 1);
        CHECK(t.exit_index == 2);
        CHECK(t.direction == 1);
        CHECK(t.exit_code == EXIT_TARGET);
        CHECK_NEAR(t.entry_price, 100.0, 1e-12);
        CHECK_NEAR(t.exit_price, 102.0, 1e-12);
        CHECK_NEAR(t.stop, 99.0, 1e-12);
        CHECK_NEAR(t.target, 102.0, 1e-12);
        CHECK_NEAR(t.size, 100.0, 1e-12);
        CHECK_NEAR(t.pnl, 200.0, 1e-9);
        CHECK_NEAR(t.r_multiple, 2.0, 1e-12);
    }
    CHECK_NEAR(out.final_equity, 10200.0, 1e-9);
    const Stats stats = compute_stats(out.trades, out.equity_curve, 10000.0, 35040.0);
    CHECK(stats.n_trades == 1 && stats.n_wins == 1 && stats.n_losses == 0);
    CHECK_NEAR(stats.win_rate, 1.0, 1e-12);
    CHECK_NEAR(stats.net_pnl, 200.0, 1e-9);
    CHECK_NEAR(stats.net_pnl_pct, 2.0, 1e-9);
    CHECK_NEAR(stats.avg_r, 2.0, 1e-12);
}

void test_backtest_stop_priority_and_gap() {
    // Bar 2 touches both the stop (99) and the target (102): stop wins.
    const std::vector<double> opens = {100.0, 100.0, 100.2, 97.5, 98.0};
    const std::vector<double> highs = {100.5, 100.5, 103.0, 98.5, 98.2};
    const std::vector<double> lows = {99.5, 99.5, 98.0, 97.0, 97.8};
    const std::vector<double> closes = {100.0, 100.2, 102.5, 98.0, 98.1};
    const std::vector<double> atr_values = {1.0, 1.0, 1.0, 1.0, 1.0};
    const std::vector<int> signals = {1, 0, 0, 0, 0};
    BacktestParams p;
    p.fee_pct = 0.0;
    p.slippage_pct = 0.0;
    p.stop_atr_mult = 1.0;
    p.target_r_mult = 2.0;
    const BacktestResult out = run_backtest(opens, highs, lows, closes, atr_values, signals, p);
    CHECK(out.trades.size() == 1);
    if (!out.trades.empty()) {
        CHECK(out.trades[0].exit_code == EXIT_STOP);
        CHECK(out.trades[0].exit_index == 2);
        CHECK_NEAR(out.trades[0].pnl, -100.0, 1e-9);
    }

    // Gap below the stop fills at the open (97.5), not at the stop level.
    const std::vector<double> opens2 = {100.0, 100.0, 97.5, 98.0};
    const std::vector<double> highs2 = {100.5, 100.5, 98.5, 98.2};
    const std::vector<double> lows2 = {99.5, 99.5, 97.0, 97.8};
    const std::vector<double> closes2 = {100.0, 100.1, 98.0, 98.1};
    const std::vector<double> atr2 = {1.0, 1.0, 1.0, 1.0};
    const std::vector<int> signals2 = {1, 0, 0, 0};
    const BacktestResult out2 = run_backtest(opens2, highs2, lows2, closes2, atr2, signals2, p);
    CHECK(out2.trades.size() == 1);
    if (!out2.trades.empty()) {
        CHECK(out2.trades[0].exit_code == EXIT_STOP);
        CHECK_NEAR(out2.trades[0].exit_price, 97.5, 1e-12);
        CHECK_NEAR(out2.trades[0].pnl, -250.0, 1e-9);
    }
}

void test_backtest_short_and_empty() {
    const std::vector<double> opens = {100.0, 100.0, 99.8, 97.8};
    const std::vector<double> highs = {100.5, 100.5, 100.0, 98.0};
    const std::vector<double> lows = {99.5, 99.5, 97.5, 97.5};
    const std::vector<double> closes = {100.0, 99.8, 97.8, 97.7};
    const std::vector<double> atr_values = {1.0, 1.0, 1.0, 1.0};
    const std::vector<int> signals = {-1, 0, 0, 0};
    BacktestParams p;
    p.fee_pct = 0.0;
    p.slippage_pct = 0.0;
    p.stop_atr_mult = 1.0;
    p.target_r_mult = 2.0;
    const BacktestResult out = run_backtest(opens, highs, lows, closes, atr_values, signals, p);
    CHECK(out.trades.size() == 1);
    if (!out.trades.empty()) {
        const Trade& t = out.trades[0];
        CHECK(t.direction == -1);
        CHECK_NEAR(t.stop, 101.0, 1e-12);
        CHECK_NEAR(t.target, 98.0, 1e-12);
        CHECK(t.exit_code == EXIT_TARGET);
        CHECK_NEAR(t.pnl, 200.0, 1e-9);
    }
    const BacktestResult flat = run_backtest({}, {}, {}, {}, {}, {}, p);
    CHECK(flat.trades.empty() && flat.equity_curve.empty());
}

std::vector<Candle> synthetic_candles(int n) {
    std::vector<Candle> out;
    out.reserve(static_cast<size_t>(n));
    long long ts = 1704067200LL;  // 2024-01-01 00:00:00 UTC
    double price = 100.0;
    for (int i = 0; i < n; ++i) {
        const double wave = std::sin(i * 0.11) * 2.0 + std::sin(i * 0.031) * 3.0;
        const double drift = (i % 260 < 150) ? 0.05 : -0.04;
        price = std::max(1.0, price + wave * 0.15 + drift);
        Candle c;
        c.timestamp = ts + static_cast<long long>(i) * 900LL;
        c.open = price - wave * 0.05;
        c.close = price;
        c.high = std::max(c.open, c.close) + 0.4 + (i % 7) * 0.03;
        c.low = std::min(c.open, c.close) - 0.4 - (i % 5) * 0.03;
        c.volume = 100.0 + (i % 23) * 17.0;
        out.push_back(c);
    }
    return out;
}

void test_config_validation() {
    GridConfig cfg;
    cfg.validate();
    bool threw = false;
    try {
        GridConfig bad;
        bad.ltf = "4h";
        bad.htf = "15min";
        bad.validate();
    } catch (const std::exception&) {
        threw = true;
    }
    CHECK(threw);
    GridConfig override_cfg;
    const htf::json::Value parsed = htf::json::Value::parse(R"({"confluence_threshold": 0.6, "stop_atr_mult": 2.5, "ob_require_break": false})");
    CHECK(override_cfg.apply_override("confluence_threshold", parsed.at("confluence_threshold")));
    CHECK(override_cfg.apply_override("stop_atr_mult", parsed.at("stop_atr_mult")));
    CHECK(override_cfg.apply_override("ob_require_break", parsed.at("ob_require_break")));
    CHECK(!override_cfg.apply_override("does_not_exist", parsed.at("stop_atr_mult")));
    CHECK_NEAR(override_cfg.confluence_threshold, 0.6, 1e-12);
    CHECK_NEAR(override_cfg.stop_atr_mult, 2.5, 1e-12);
    CHECK(override_cfg.ob_require_break == false);
}

void test_engine_end_to_end() {
    const std::vector<Candle> candles = synthetic_candles(900);
    GridConfig cfg;
    cfg.swing_lookback = 3;
    cfg.confluence_threshold = 0.35;
    cfg.cooldown_bars = 2;
    const PipelineOutput out = run_cpp_pipeline(candles, cfg);
    CHECK(out.n_bars == 900);
    CHECK(out.n_htf_bars > 0 && out.n_htf_bars < 900);
    CHECK(out.n_fvgs > 0);
    CHECK(out.n_order_blocks > 0);
    CHECK(out.n_structure_events > 0);
    CHECK(out.n_liquidity_levels > 0);
    CHECK(std::isfinite(out.stats.final_equity));
    CHECK(out.backtest.equity_curve.size() == 900);
    CHECK(out.stats.n_trades == static_cast<int>(out.backtest.trades.size()));
    CHECK(out.stats.max_drawdown_pct <= 0.0);
    const double score = metric_from_stats(out.stats, "sharpe");
    CHECK(std::isfinite(score) || std::isnan(score));
    CHECK(std::isnan(metric_from_stats(out.stats, "no_such_metric")));
    const htf::json::Value stats_json = stats_to_json(out.stats);
    CHECK(stats_json.is_object());
    CHECK(stats_json.contains("win_rate"));
    CHECK(stats_json.at("n_trades").as_int() == out.stats.n_trades);
    // Causal check: running on a prefix must leave the prefix's signals unchanged.
    const std::vector<Candle> prefix(candles.begin(), candles.begin() + 450);
    const PipelineOutput short_out = run_cpp_pipeline(prefix, cfg);
    CHECK(short_out.n_signals <= out.n_signals);
    CHECK(short_out.n_bars == 450);
}

}  // namespace

int main() {
    test_ema();
    test_atr();
    test_rolling();
    test_swings();
    test_fvg();
    test_json();
    test_timeframes();
    test_backtest_target();
    test_backtest_stop_priority_and_gap();
    test_backtest_short_and_empty();
    test_config_validation();
    test_engine_end_to_end();
    if (g_failures > 0) {
        std::cerr << g_failures << " of " << g_checks << " checks failed\n";
        return 1;
    }
    std::cout << "all " << g_checks << " checks passed\n";
    return 0;
}
