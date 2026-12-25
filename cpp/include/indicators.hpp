// Vectorised, causal indicators used by the HTF grid-search engine (C++17).
#pragma once

#include <vector>

namespace htf {

/// One OHLCV bar with a UTC epoch timestamp in seconds.
struct Candle {
    long long timestamp = 0;
    double open = 0.0;
    double high = 0.0;
    double low = 0.0;
    double close = 0.0;
    double volume = 0.0;
};

/// Raw Fair Value Gap candidate. `direction` is +1 (bullish) or -1 (bearish).
struct RawFvg {
    int index = 0;
    int direction = 1;
    double top = 0.0;
    double bottom = 0.0;
};

/// Causal exponential moving average: `alpha = 2 / (period + 1)`, seeded with
/// the first valid value (equivalent to pandas `ewm(span, adjust=False, min_periods=1)`).
std::vector<double> ema(const std::vector<double>& values, int period);

/// True Range per bar. The first bar uses `high - low`.
std::vector<double> true_range(const std::vector<double>& high,
                               const std::vector<double>& low,
                               const std::vector<double>& close);

/// Wilder Average True Range (`alpha = 1 / period`, seeded with the first TR).
std::vector<double> atr(const std::vector<double>& high,
                        const std::vector<double>& low,
                        const std::vector<double>& close,
                        int period);

/// Rolling maximum / minimum over a trailing window (inclusive of current bar).
std::vector<double> rolling_max(const std::vector<double>& values, int window);
std::vector<double> rolling_min(const std::vector<double>& values, int window);

/// Rolling mean over a trailing window, NaN until `min_periods` values exist.
std::vector<double> rolling_mean(const std::vector<double>& values, int window, int min_periods);

/// Confirmed fractal swing indices. A swing at `i` is strictly above (highs)
/// or below (lows) every other bar in `[i - lookback, i + lookback]`; ties are
/// ignored. The Python layer confirms it at `i + lookback`.
void detect_swings(const std::vector<double>& high,
                   const std::vector<double>& low,
                   int lookback,
                   std::vector<int>& out_highs,
                   std::vector<int>& out_lows);

/// Three-candle Fair Value Gap candidates (raw, no fill tracking).
std::vector<RawFvg> detect_fvg(const std::vector<double>& high,
                               const std::vector<double>& low,
                               double min_size_pct);

}  // namespace htf
