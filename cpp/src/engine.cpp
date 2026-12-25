#include "engine.hpp"

#include <algorithm>
#include <cctype>
#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <fstream>
#include <limits>
#include <sstream>
#include <stdexcept>

namespace htf {

namespace {

const double kNaN = std::numeric_limits<double>::quiet_NaN();

std::string trim(const std::string& s) {
    size_t start = 0;
    while (start < s.size() && std::isspace(static_cast<unsigned char>(s[start]))) {
        ++start;
    }
    size_t end = s.size();
    while (end > start && std::isspace(static_cast<unsigned char>(s[end - 1]))) {
        --end;
    }
    return s.substr(start, end - start);
}

long long days_from_civil(long long y, int m, int d) {
    y -= m <= 2 ? 1 : 0;
    const long long era = (y >= 0 ? y : y - 399) / 400;
    const unsigned yoe = static_cast<unsigned>(y - era * 400);
    const unsigned doy = static_cast<unsigned>((153 * (m + (m > 2 ? -3 : 9)) + 2) / 5 + d - 1);
    const unsigned doe = yoe * 365 + yoe / 4 - yoe / 100 + doy;
    return era * 146097 + static_cast<long long>(doe) - 719468;
}

long long floor_bucket(long long ts, long long sec) {
    if (sec <= 0) {
        return ts;
    }
    if (ts >= 0) {
        return (ts / sec) * sec;
    }
    return -(((-ts) + sec - 1) / sec) * sec;
}

struct Sw {
    int index = 0;
    int confirmed_at = 0;
    double price = 0.0;
    bool is_high = true;
};

struct Gap {
    int index = 0;
    int direction = 1;
    double top = 0.0;
    double bottom = 0.0;
    int filled_at = -1;
    double filled_pct = 0.0;
};

struct Ob {
    int index = 0;
    int confirmed_at = 0;
    int direction = 1;
    double top = 0.0;
    double bottom = 0.0;
    int mitigated_at = -1;
};

struct Pool {
    bool buy = true;
    double anchor = 0.0;
    int touches = 0;
    int first_index = 0;
    int last_index = 0;
    int confirmed_at = -1;
    bool swept = false;
    int swept_at = -1;
};

struct Sweep {
    int index = 0;
    bool sell = false;
    double price = 0.0;
};

}  // namespace

// ----------------------------------------------------------------------------- timeframes
double timeframe_seconds(const std::string& timeframe) {
    std::string raw = trim(timeframe);
    std::string low = raw;
    std::transform(low.begin(), low.end(), low.begin(), [](unsigned char c) { return static_cast<char>(std::tolower(c)); });
    if (low.empty()) {
        throw std::runtime_error("timeframe must be a non-empty string");
    }
    if (low == "1mo" || low == "1month" || low == "1ms" || low == "ms" || low == "monthly") {
        return 30.0 * 86400.0;
    }
    size_t pos = 0;
    while (pos < low.size() && std::isdigit(static_cast<unsigned char>(low[pos]))) {
        ++pos;
    }
    if (pos == 0) {
        throw std::runtime_error("unsupported timeframe: " + timeframe);
    }
    const int amount = std::atoi(low.substr(0, pos).c_str());
    if (amount <= 0) {
        throw std::runtime_error("timeframe amount must be positive: " + timeframe);
    }
    std::string unit = trim(low.substr(pos));
    double seconds = 0.0;
    if (unit == "m" || unit == "min" || unit == "mins" || unit == "minute" || unit == "minutes" || unit == "t") {
        seconds = 60.0;
    } else if (unit == "h" || unit == "hour" || unit == "hours") {
        seconds = 3600.0;
    } else if (unit == "d" || unit == "day" || unit == "days") {
        seconds = 86400.0;
    } else if (unit == "w" || unit == "week" || unit == "weeks" || unit == "wk") {
        seconds = 604800.0;
    } else {
        throw std::runtime_error("unsupported timeframe unit in " + timeframe);
    }
    return static_cast<double>(amount) * seconds;
}

long long parse_timestamp(const std::string& text) {
    int year = 0, month = 0, day = 0, hour = 0, minute = 0, second = 0;
    const int parsed = std::sscanf(text.c_str(), "%d-%d-%d%*c%d:%d:%d", &year, &month, &day, &hour, &minute, &second);
    if (parsed != 6 || month < 1 || month > 12 || day < 1 || day > 31 || hour < 0 || hour > 23 || minute < 0 || minute > 59 ||
        second < 0 || second > 60) {
        throw std::runtime_error("invalid timestamp: " + text);
    }
    const long long days = days_from_civil(static_cast<long long>(year), month, day);
    return days * 86400LL + static_cast<long long>(hour) * 3600LL + static_cast<long long>(minute) * 60LL + second;
}

std::vector<Candle> load_csv(const std::string& path) {
    std::ifstream in(path);
    if (!in.is_open()) {
        throw std::runtime_error("cannot open CSV file: " + path);
    }
    std::vector<Candle> rows;
    std::string line;
    bool first_line = true;
    while (std::getline(in, line)) {
        if (!line.empty() && line.back() == '\r') {
            line.pop_back();
        }
        if (trim(line).empty()) {
            continue;
        }
        if (first_line) {
            first_line = false;
            std::string low = line;
            std::transform(low.begin(), low.end(), low.begin(), [](unsigned char c) { return static_cast<char>(std::tolower(c)); });
            if (low.find("timestamp") != std::string::npos) {
                continue;  // header row
            }
        }
        std::vector<std::string> fields;
        std::stringstream ss(line);
        std::string cell;
        while (std::getline(ss, cell, ',')) {
            fields.push_back(trim(cell));
        }
        if (fields.size() < 6) {
            continue;
        }
        Candle c;
        try {
            c.timestamp = parse_timestamp(fields[0]);
        } catch (const std::exception&) {
            continue;
        }
        char* end_ptr = nullptr;
        auto parse_double = [&fields, &end_ptr](size_t idx, double& out) -> bool {
            const std::string& token = fields[idx];
            if (token.empty()) {
                return false;
            }
            end_ptr = nullptr;
            const double v = std::strtod(token.c_str(), &end_ptr);
            if (end_ptr == token.c_str() || !std::isfinite(v)) {
                return false;
            }
            out = v;
            return true;
        };
        if (!parse_double(1, c.open) || !parse_double(2, c.high) || !parse_double(3, c.low) || !parse_double(4, c.close)) {
            continue;
        }
        if (!parse_double(5, c.volume) || c.volume < 0.0) {
            c.volume = 0.0;
        }
        if (!(c.open > 0.0 && c.high > 0.0 && c.low > 0.0 && c.close > 0.0)) {
            continue;
        }
        rows.push_back(c);
    }
    if (rows.empty()) {
        throw std::runtime_error("no valid candles found in CSV: " + path);
    }
    std::stable_sort(rows.begin(), rows.end(), [](const Candle& a, const Candle& b) { return a.timestamp < b.timestamp; });
    std::vector<Candle> out;
    out.reserve(rows.size());
    for (const Candle& c : rows) {
        if (!out.empty() && out.back().timestamp == c.timestamp) {
            out.back() = c;  // keep last duplicate
            continue;
        }
        out.push_back(c);
    }
    for (Candle& c : out) {
        c.high = std::max(c.high, std::max(c.open, c.close));
        c.low = std::min(c.low, std::min(c.open, c.close));
    }
    return out;
}

// ----------------------------------------------------------------------------- GridConfig
GridConfig::GridConfig() {
    factor_weights = {
        {"htf_trend", 1.5},
        {"htf_candle", 1.0},
        {"range_position", 1.0},
        {"liquidity_sweep", 1.0},
        {"fvg", 1.2},
        {"order_block", 1.2},
        {"structure", 1.3},
        {"momentum", 0.8},
        {"volume", 0.6},
    };
}

bool GridConfig::apply_override(const std::string& key, const json::Value& value) {
    auto num = [&value]() { return value.is_number() ? value.as_number() : 0.0; };
    auto as_int = [&num]() { return static_cast<int>(std::llround(num())); };
    auto as_bool = [&value]() {
        if (value.is_bool()) {
            return value.as_bool();
        }
        return value.is_number() && value.as_number() != 0.0;
    };

    if (key == "ltf") { ltf = value.as_string(); return true; }
    if (key == "htf") { htf = value.as_string(); return true; }
    if (key == "swing_lookback") { swing_lookback = as_int(); return true; }
    if (key == "swing_max_age") { swing_max_age = as_int(); return true; }
    if (key == "ob_lookback") { ob_lookback = as_int(); return true; }
    if (key == "ob_require_break") { ob_require_break = as_bool(); return true; }
    if (key == "ob_max_age") { ob_max_age = as_int(); return true; }
    if (key == "fvg_min_size_pct") { fvg_min_size_pct = num(); return true; }
    if (key == "fvg_max_age") { fvg_max_age = as_int(); return true; }
    if (key == "liquidity_tolerance_pct") { liquidity_tolerance_pct = num(); return true; }
    if (key == "liquidity_min_touches") { liquidity_min_touches = as_int(); return true; }
    if (key == "sweep_lookback") { sweep_lookback = as_int(); return true; }
    if (key == "dealing_range_lookback") { dealing_range_lookback = as_int(); return true; }
    if (key == "confluence_threshold" || key == "confluence" || key == "threshold") { confluence_threshold = num(); return true; }
    if (key == "factor_weights" || key == "weights") {
        if (!value.is_object()) {
            return false;
        }
        for (const auto& kv : value.members()) {
            if (kv.second.is_number()) {
                factor_weights[kv.first] = kv.second.as_number();
            }
        }
        return true;
    }
    if (key == "atr_period") { atr_period = as_int(); return true; }
    if (key == "stop_atr_mult") { stop_atr_mult = num(); return true; }
    if (key == "target_r_mult") { target_r_mult = num(); return true; }
    if (key == "max_bars_in_trade") { max_bars_in_trade = as_int(); return true; }
    if (key == "cooldown_bars") { cooldown_bars = as_int(); return true; }
    if (key == "initial_equity") { initial_equity = num(); return true; }
    if (key == "risk_per_trade") { risk_per_trade = num(); return true; }
    if (key == "fee_pct") { fee_pct = num(); return true; }
    if (key == "slippage_pct") { slippage_pct = num(); return true; }
    return false;
}

GridConfig GridConfig::from_json(const json::Value& obj) {
    GridConfig cfg;
    if (obj.is_object()) {
        for (const auto& kv : obj.members()) {
            cfg.apply_override(kv.first, kv.second);
        }
    }
    return cfg;
}

void GridConfig::validate() const {
    const double ltf_sec = timeframe_seconds(ltf);
    const double htf_sec = timeframe_seconds(htf);
    if (ltf_sec >= htf_sec) {
        throw std::runtime_error("ltf must be lower than htf");
    }
    auto require = [](bool condition, const char* message) {
        if (!condition) {
            throw std::runtime_error(message);
        }
    };
    require(atr_period > 0, "atr_period must be positive");
    require(stop_atr_mult > 0.0, "stop_atr_mult must be positive");
    require(target_r_mult > 0.0, "target_r_mult must be positive");
    require(max_bars_in_trade > 0, "max_bars_in_trade must be positive");
    require(initial_equity > 0.0, "initial_equity must be positive");
    require(risk_per_trade > 0.0 && risk_per_trade <= 1.0, "risk_per_trade must be in (0, 1]");
    require(swing_lookback >= 1, "swing_lookback must be positive");
    require(dealing_range_lookback >= 1, "dealing_range_lookback must be positive");
    require(swing_max_age >= 0 && ob_lookback >= 0 && ob_max_age >= 0 && fvg_max_age >= 0, "max_age / lookback values must be non-negative");
    require(fvg_min_size_pct >= 0.0, "fvg_min_size_pct must be non-negative");
    require(liquidity_tolerance_pct >= 0.0, "liquidity_tolerance_pct must be non-negative");
    require(liquidity_min_touches >= 2, "liquidity_min_touches must be at least 2");
    require(sweep_lookback >= 0 && cooldown_bars >= 0, "sweep_lookback and cooldown_bars must be non-negative");
    require(fee_pct >= 0.0 && slippage_pct >= 0.0, "fee_pct and slippage_pct must be non-negative");
    require(confluence_threshold >= 0.0 && confluence_threshold <= 1.0, "confluence_threshold must be between 0 and 1");
    double total = 0.0;
    for (const auto& kv : factor_weights) {
        require(kv.second >= 0.0, "factor weights must be non-negative");
        require(kv.first == "htf_trend" || kv.first == "htf_candle" || kv.first == "range_position" ||
                    kv.first == "liquidity_sweep" || kv.first == "fvg" || kv.first == "order_block" ||
                    kv.first == "structure" || kv.first == "momentum" || kv.first == "volume",
                "unknown factor weight");
        total += kv.second;
    }
    require(total > 0.0, "at least one factor weight must be positive");
}

// ----------------------------------------------------------------------------- JSON views
json::Value stats_to_json(const Stats& s) {
    json::Value out = json::Value::object();
    out["n_trades"] = s.n_trades;
    out["n_wins"] = s.n_wins;
    out["n_losses"] = s.n_losses;
    out["win_rate"] = s.win_rate;
    out["profit_factor"] = s.profit_factor;
    out["net_pnl"] = s.net_pnl;
    out["net_pnl_pct"] = s.net_pnl_pct;
    out["avg_r"] = s.avg_r;
    out["expectancy"] = s.expectancy;
    out["avg_win"] = s.avg_win;
    out["avg_loss"] = s.avg_loss;
    out["gross_profit"] = s.gross_profit;
    out["gross_loss"] = s.gross_loss;
    out["fees_paid"] = s.fees_paid;
    out["max_drawdown_pct"] = s.max_drawdown_pct;
    out["max_drawdown_abs"] = s.max_drawdown_abs;
    out["sharpe"] = s.sharpe;
    out["sortino"] = s.sortino;
    out["calmar"] = s.calmar;
    out["recovery_factor"] = s.recovery_factor;
    out["final_equity"] = s.final_equity;
    out["initial_equity"] = s.initial_equity;
    out["avg_bars_held"] = s.avg_bars_held;
    json::Value reasons = json::Value::object();
    for (const auto& kv : s.exit_reasons) {
        reasons[kv.first] = kv.second;
    }
    out["exit_reasons"] = reasons;
    return out;
}

json::Value summary_to_json(const PipelineOutput& o) {
    json::Value out = json::Value::object();
    out["n_bars"] = o.n_bars;
    out["n_htf_bars"] = o.n_htf_bars;
    out["n_signals"] = o.n_signals;
    out["n_trades"] = o.stats.n_trades;
    out["n_structure_events"] = o.n_structure_events;
    out["n_order_blocks"] = o.n_order_blocks;
    out["n_fvgs"] = o.n_fvgs;
    out["n_liquidity_levels"] = o.n_liquidity_levels;
    out["n_sweeps"] = o.n_sweeps;
    return out;
}

double metric_from_stats(const Stats& s, const std::string& metric) {
    if (metric == "sharpe") return s.sharpe;
    if (metric == "sortino") return s.sortino;
    if (metric == "profit_factor") return s.profit_factor;
    if (metric == "net_pnl") return s.net_pnl;
    if (metric == "net_pnl_pct") return s.net_pnl_pct;
    if (metric == "win_rate") return s.win_rate;
    if (metric == "avg_r") return s.avg_r;
    if (metric == "expectancy") return s.expectancy;
    if (metric == "calmar") return s.calmar;
    if (metric == "recovery_factor") return s.recovery_factor;
    if (metric == "max_drawdown_pct") return s.max_drawdown_pct;
    if (metric == "final_equity") return s.final_equity;
    return kNaN;
}

// ----------------------------------------------------------------------------- pipeline
PipelineOutput run_cpp_pipeline(const std::vector<Candle>& candles, const GridConfig& cfg) {
    cfg.validate();
    PipelineOutput out;
    const int n = static_cast<int>(candles.size());
    out.n_bars = n;
    if (n == 0) {
        out.stats.initial_equity = cfg.initial_equity;
        out.stats.final_equity = cfg.initial_equity;
        return out;
    }

    std::vector<double> open(n), high(n), low(n), close(n), volume(n);
    std::vector<long long> ts(n);
    for (int i = 0; i < n; ++i) {
        ts[i] = candles[static_cast<size_t>(i)].timestamp;
        open[i] = candles[static_cast<size_t>(i)].open;
        high[i] = candles[static_cast<size_t>(i)].high;
        low[i] = candles[static_cast<size_t>(i)].low;
        close[i] = candles[static_cast<size_t>(i)].close;
        volume[i] = candles[static_cast<size_t>(i)].volume;
    }
    const std::vector<double> atr_l = atr(high, low, close, cfg.atr_period);

    // ---- 1. Causal HTF resampling + indicators -------------------------------------
    const long long ltf_sec = static_cast<long long>(std::llround(timeframe_seconds(cfg.ltf)));
    const long long htf_sec = static_cast<long long>(std::llround(timeframe_seconds(cfg.htf)));
    std::vector<long long> h_bucket, h_avail;
    std::vector<double> h_open, h_high, h_low, h_close, h_vol;
    for (int i = 0; i < n; ++i) {
        const long long bucket = floor_bucket(ts[i], htf_sec);
        if (h_bucket.empty() || h_bucket.back() != bucket) {
            h_bucket.push_back(bucket);
            h_avail.push_back(bucket + htf_sec);
            h_open.push_back(open[i]);
            h_high.push_back(high[i]);
            h_low.push_back(low[i]);
            h_close.push_back(close[i]);
            h_vol.push_back(volume[i]);
        } else {
            h_high.back() = std::max(h_high.back(), high[i]);
            h_low.back() = std::min(h_low.back(), low[i]);
            h_close.back() = close[i];
            h_vol.back() += volume[i];
        }
    }
    out.n_htf_bars = static_cast<int>(h_bucket.size());
    const std::vector<double> h_ema20 = ema(h_close, 20);
    std::vector<int> htf_idx(n, -1);
    {
        int hi = -1;
        for (int i = 0; i < n; ++i) {
            while (hi + 1 < static_cast<int>(h_avail.size()) && h_avail[static_cast<size_t>(hi + 1)] <= ts[i]) {
                ++hi;
            }
            htf_idx[static_cast<size_t>(i)] = hi;
        }
    }

    // ---- 2. Confirmed fractal swings ------------------------------------------------
    std::vector<int> swing_high_idx, swing_low_idx;
    detect_swings(high, low, cfg.swing_lookback, swing_high_idx, swing_low_idx);
    std::vector<Sw> swings;
    for (int idx : swing_high_idx) {
        Sw s;
        s.index = idx;
        s.confirmed_at = std::min(n - 1, idx + cfg.swing_lookback);
        s.price = high[idx];
        s.is_high = true;
        swings.push_back(s);
    }
    for (int idx : swing_low_idx) {
        Sw s;
        s.index = idx;
        s.confirmed_at = std::min(n - 1, idx + cfg.swing_lookback);
        s.price = low[idx];
        s.is_high = false;
        swings.push_back(s);
    }
    std::stable_sort(swings.begin(), swings.end(), [](const Sw& a, const Sw& b) {
        if (a.index != b.index) return a.index < b.index;
        return static_cast<int>(a.is_high) > static_cast<int>(b.is_high);
    });

    // ---- 3. Market structure (BOS / CHoCH) ------------------------------------------
    std::vector<std::vector<int>> conf_high(n), conf_low(n);
    for (size_t k = 0; k < swings.size(); ++k) {
        const int c = swings[k].confirmed_at;
        if (c >= 0 && c < n) {
            if (swings[k].is_high) {
                conf_high[static_cast<size_t>(c)].push_back(static_cast<int>(k));
            } else {
                conf_low[static_cast<size_t>(c)].push_back(static_cast<int>(k));
            }
        }
    }
    std::vector<double> f_structure(n, 0.0);
    {
        int trend = 0;  // +1 bull, -1 bear, 0 neutral
        int latest_high = -1, latest_low = -1;
        bool high_broken = true, low_broken = true;
        for (int t = 0; t < n; ++t) {
            for (int k : conf_high[static_cast<size_t>(t)]) {
                if (latest_high < 0 || swings[static_cast<size_t>(k)].index >= swings[static_cast<size_t>(latest_high)].index) {
                    latest_high = k;
                    high_broken = false;
                }
            }
            for (int k : conf_low[static_cast<size_t>(t)]) {
                if (latest_low < 0 || swings[static_cast<size_t>(k)].index >= swings[static_cast<size_t>(latest_low)].index) {
                    latest_low = k;
                    low_broken = false;
                }
            }
            if (latest_high >= 0 && !high_broken && close[t] > swings[static_cast<size_t>(latest_high)].price) {
                out.n_structure_events += 1;
                high_broken = true;
                trend = 1;
            }
            if (latest_low >= 0 && !low_broken && close[t] < swings[static_cast<size_t>(latest_low)].price) {
                out.n_structure_events += 1;
                low_broken = true;
                trend = -1;
            }
            f_structure[t] = static_cast<double>(trend);
        }
    }

    // ---- 4. Dealing range / premium-discount ---------------------------------------
    const std::vector<double> dr_high = rolling_max(high, cfg.dealing_range_lookback);
    const std::vector<double> dr_low = rolling_min(low, cfg.dealing_range_lookback);
    std::vector<double> f_range(n, 0.0);
    for (int t = 0; t < n; ++t) {
        const double width = dr_high[t] - dr_low[t];
        const double pos = (width > 0.0 && std::isfinite(width)) ? std::clamp((close[t] - dr_low[t]) / width, 0.0, 1.0) : 0.5;
        f_range[t] = pos < 0.4 ? 1.0 : (pos > 0.6 ? -1.0 : 0.0);
    }

    // ---- 5. Fair Value Gaps + fill tracking -----------------------------------------
    std::vector<Gap> gaps;
    for (const RawFvg& raw : detect_fvg(high, low, cfg.fvg_min_size_pct)) {
        Gap g;
        g.index = raw.index;
        g.direction = raw.direction;
        g.top = raw.top;
        g.bottom = raw.bottom;
        const double height = g.top - g.bottom;
        g.filled_pct = 0.0;
        g.filled_at = -1;
        if (height > 0.0) {
            for (int k = g.index + 1; k < n; ++k) {
                if (g.direction > 0) {
                    if (low[k] <= g.bottom) {
                        g.filled_pct = 1.0;
                        g.filled_at = k;
                        break;
                    }
                    g.filled_pct = std::max(g.filled_pct, std::clamp((g.top - low[k]) / height, 0.0, 1.0));
                } else {
                    if (high[k] >= g.top) {
                        g.filled_pct = 1.0;
                        g.filled_at = k;
                        break;
                    }
                    g.filled_pct = std::max(g.filled_pct, std::clamp((high[k] - g.bottom) / height, 0.0, 1.0));
                }
            }
        }
        gaps.push_back(g);
    }
    out.n_fvgs = static_cast<int>(gaps.size());
    std::vector<double> f_fvg(n, 0.0);
    for (int t = 0; t < n; ++t) {
        int best = -1;
        for (size_t k = 0; k < gaps.size(); ++k) {
            const Gap& g = gaps[k];
            if (g.index > t) {
                break;
            }
            if (t - g.index > cfg.fvg_max_age) {
                continue;
            }
            if (g.filled_at >= 0 && t >= g.filled_at) {
                continue;
            }
            if (best < 0 || g.index >= gaps[static_cast<size_t>(best)].index) {
                best = static_cast<int>(k);
            }
        }
        if (best >= 0) {
            f_fvg[t] = gaps[static_cast<size_t>(best)].direction > 0 ? 1.0 : -1.0;
        }
    }

    // ---- 6. Order blocks ------------------------------------------------------------
    std::vector<Ob> obs;
    {
        const int lb = std::max(2, cfg.ob_lookback);
        for (int i = 0; i + 1 < n; ++i) {
            const int window_start = std::max(0, i - lb + 1);
            const bool bearish = close[i] < open[i];
            const bool bullish_next = close[i + 1] > open[i + 1];
            if (bearish && bullish_next) {
                double min_low = low[i];
                for (int k = window_start; k <= i; ++k) {
                    min_low = std::min(min_low, low[k]);
                }
                const bool local_low = low[i] <= min_low && low[i] <= low[i + 1];
                const double top = open[i];
                const double bottom = close[i];
                const bool breaks = close[i + 1] > top;
                if (local_low && (breaks || !cfg.ob_require_break)) {
                    Ob ob;
                    ob.index = i;
                    ob.confirmed_at = i + 1;
                    ob.direction = 1;
                    ob.top = top;
                    ob.bottom = bottom;
                    ob.mitigated_at = -1;
                    const double mid = (top + bottom) / 2.0;
                    for (int k = i + 2; k < n; ++k) {
                        if (low[k] <= mid) {
                            ob.mitigated_at = k;
                            break;
                        }
                    }
                    obs.push_back(ob);
                }
            }
            const bool bullish = close[i] > open[i];
            const bool bearish_next = close[i + 1] < open[i + 1];
            if (bullish && bearish_next) {
                double max_high = high[i];
                for (int k = window_start; k <= i; ++k) {
                    max_high = std::max(max_high, high[k]);
                }
                const bool local_high = high[i] >= max_high && high[i] >= high[i + 1];
                const double bottom = open[i];
                const double top = close[i];
                const bool breaks = close[i + 1] < bottom;
                if (local_high && (breaks || !cfg.ob_require_break)) {
                    Ob ob;
                    ob.index = i;
                    ob.confirmed_at = i + 1;
                    ob.direction = -1;
                    ob.top = top;
                    ob.bottom = bottom;
                    ob.mitigated_at = -1;
                    const double mid = (top + bottom) / 2.0;
                    for (int k = i + 2; k < n; ++k) {
                        if (high[k] >= mid) {
                            ob.mitigated_at = k;
                            break;
                        }
                    }
                    obs.push_back(ob);
                }
            }
        }
    }
    out.n_order_blocks = static_cast<int>(obs.size());
    std::vector<double> f_ob(n, 0.0);
    for (int t = 0; t < n; ++t) {
        int best = -1;
        for (size_t k = 0; k < obs.size(); ++k) {
            const Ob& ob = obs[k];
            if (ob.confirmed_at > t) {
                continue;
            }
            if (t - ob.index > cfg.ob_max_age) {
                continue;
            }
            if (ob.mitigated_at >= 0 && t >= ob.mitigated_at) {
                continue;
            }
            if (best < 0 || ob.index >= obs[static_cast<size_t>(best)].index) {
                best = static_cast<int>(k);
            }
        }
        if (best >= 0) {
            f_ob[t] = obs[static_cast<size_t>(best)].direction > 0 ? 1.0 : -1.0;
        }
    }

    // ---- 7. Liquidity pools + sweeps ------------------------------------------------
    std::vector<Pool> pools;
    {
        auto add_pool = [&pools, &cfg](const Sw& sw, bool buy) {
            int match = -1;
            for (size_t p = 0; p < pools.size(); ++p) {
                if (pools[p].buy != buy) {
                    continue;
                }
                const double anchor = pools[p].anchor;
                if (anchor > 0.0 && std::fabs(sw.price - anchor) / anchor * 100.0 <= cfg.liquidity_tolerance_pct) {
                    match = static_cast<int>(p);
                    break;
                }
            }
            if (match < 0) {
                Pool p;
                p.buy = buy;
                p.anchor = sw.price;
                p.touches = 1;
                p.first_index = sw.index;
                p.last_index = sw.index;
                p.confirmed_at = -1;
                pools.push_back(p);
            } else {
                Pool& p = pools[static_cast<size_t>(match)];
                p.touches += 1;
                p.last_index = sw.index;
                if (p.confirmed_at < 0 && p.touches >= std::max(2, cfg.liquidity_min_touches)) {
                    p.confirmed_at = sw.confirmed_at;
                }
            }
        };
        for (const Sw& s : swings) {
            if (s.is_high) {
                add_pool(s, true);
            }
        }
        for (const Sw& s : swings) {
            if (!s.is_high) {
                add_pool(s, false);
            }
        }
    }
    std::vector<Pool> levels;
    for (const Pool& p : pools) {
        if (p.confirmed_at >= 0) {
            levels.push_back(p);
        }
    }
    out.n_liquidity_levels = static_cast<int>(levels.size());
    std::vector<Sweep> sweeps;
    for (Pool& level : levels) {
        int start = level.confirmed_at >= 0 ? level.confirmed_at : level.last_index + 1;
        start = std::max(start, level.first_index + 1);
        if (start >= n) {
            continue;
        }
        for (int j = start; j < n; ++j) {
            if (level.buy) {
                if (high[j] > level.anchor && close[j] < level.anchor) {
                    level.swept = true;
                    level.swept_at = j;
                    sweeps.push_back(Sweep{j, false, level.anchor});
                    break;
                }
            } else {
                if (low[j] < level.anchor && close[j] > level.anchor) {
                    level.swept = true;
                    level.swept_at = j;
                    sweeps.push_back(Sweep{j, true, level.anchor});
                    break;
                }
            }
        }
    }
    std::stable_sort(sweeps.begin(), sweeps.end(), [](const Sweep& a, const Sweep& b) { return a.index < b.index; });
    out.n_sweeps = static_cast<int>(sweeps.size());
    std::vector<double> f_sweep(n, 0.0);
    for (int t = 0; t < n; ++t) {
        int best = -1;
        for (size_t k = 0; k < sweeps.size(); ++k) {
            const Sweep& s = sweeps[k];
            if (s.index > t) {
                break;
            }
            if (t - s.index > cfg.sweep_lookback) {
                continue;
            }
            if (best < 0 || s.index >= sweeps[static_cast<size_t>(best)].index) {
                best = static_cast<int>(k);
            }
        }
        if (best >= 0) {
            f_sweep[t] = sweeps[static_cast<size_t>(best)].sell ? 1.0 : -1.0;
        }
    }

    // ---- 8. Remaining factors: HTF bias, momentum, volume ---------------------------
    std::vector<double> f_htf_trend(n, 0.0), f_htf_candle(n, 0.0), f_momentum(n, 0.0), f_volume(n, 0.0);
    const std::vector<double> vol_ma = rolling_mean(volume, 20, 5);
    for (int t = 0; t < n; ++t) {
        const int hi = htf_idx[static_cast<size_t>(t)];
        if (hi >= 0) {
            const double ema20 = h_ema20[static_cast<size_t>(hi)];
            if (std::isfinite(ema20) && std::isfinite(close[t])) {
                f_htf_trend[t] = close[t] > ema20 ? 1.0 : -1.0;
            }
            const double hc = h_close[static_cast<size_t>(hi)];
            const double ho = h_open[static_cast<size_t>(hi)];
            if (std::isfinite(hc) && std::isfinite(ho)) {
                f_htf_candle[t] = hc > ho ? 1.0 : (hc < ho ? -1.0 : 0.0);
            }
        }
        if (t >= 10 && close[t - 10] > 0.0 && std::isfinite(atr_l[t]) && close[t] > 0.0) {
            const double roc10 = (close[t] - close[t - 10]) / close[t - 10];
            const double threshold = 0.25 * (atr_l[t] / close[t]);
            if (roc10 > threshold) {
                f_momentum[t] = 1.0;
            } else if (roc10 < -threshold) {
                f_momentum[t] = -1.0;
            }
        }
        if (std::isfinite(vol_ma[t]) && vol_ma[t] > 0.0) {
            const double ratio = volume[t] / vol_ma[t];
            const int direction = close[t] > open[t] ? 1 : (close[t] < open[t] ? -1 : 0);
            if (ratio >= 1.2 && direction != 0) {
                f_volume[t] = static_cast<double>(direction);
            }
        }
    }

    // ---- 9. Weighted confluence score + signals -------------------------------------
    const char* factor_names[9] = {"htf_trend", "htf_candle", "range_position", "liquidity_sweep", "fvg",
                                   "order_block", "structure", "momentum", "volume"};
    double weights[9];
    double total_weight = 0.0;
    for (int k = 0; k < 9; ++k) {
        auto it = cfg.factor_weights.find(factor_names[k]);
        weights[k] = it == cfg.factor_weights.end() ? 0.0 : it->second;
        total_weight += weights[k];
    }
    if (!(total_weight > 0.0)) {
        throw std::runtime_error("at least one factor weight must be positive");
    }
    std::vector<double> score(n, 0.0);
    std::vector<int> signals(n, 0);
    int last_signal = -1000000000;
    for (int t = 0; t < n; ++t) {
        const double raw[9] = {f_htf_trend[t], f_htf_candle[t], f_range[t], f_sweep[t], f_fvg[t],
                               f_ob[t], f_structure[t], f_momentum[t], f_volume[t]};
        double weighted = 0.0;
        for (int k = 0; k < 9; ++k) {
            weighted += weights[k] * std::clamp(raw[k], -1.0, 1.0);
        }
        score[t] = std::clamp(weighted / total_weight, -1.0, 1.0);

        // Signals require at least one completed HTF candle (htf_close & htf_ema20 non-NaN).
        if (htf_idx[static_cast<size_t>(t)] < 0) {
            continue;
        }
        if (last_signal >= 0 && (t - last_signal) <= cfg.cooldown_bars) {
            continue;
        }
        if (score[t] >= cfg.confluence_threshold) {
            signals[t] = 1;
            last_signal = t;
            out.n_signals += 1;
        } else if (score[t] <= -cfg.confluence_threshold) {
            signals[t] = -1;
            last_signal = t;
            out.n_signals += 1;
        }
    }

    // ---- 10. Backtest + stats -------------------------------------------------------
    BacktestParams params;
    params.initial_equity = cfg.initial_equity;
    params.risk_per_trade = cfg.risk_per_trade;
    params.fee_pct = cfg.fee_pct;
    params.slippage_pct = cfg.slippage_pct;
    params.stop_atr_mult = cfg.stop_atr_mult;
    params.target_r_mult = cfg.target_r_mult;
    params.max_bars_in_trade = cfg.max_bars_in_trade;
    out.backtest = run_backtest(open, high, low, close, atr_l, signals, params);
    const double bars_per_year = ltf_sec > 0 ? 365.0 * 24.0 * 60.0 * 60.0 / static_cast<double>(ltf_sec) : 0.0;
    out.stats = compute_stats(out.backtest.trades, out.backtest.equity_curve, cfg.initial_equity, bars_per_year);
    return out;
}

}  // namespace htf
