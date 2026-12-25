#include "indicators.hpp"

#include <algorithm>
#include <cmath>
#include <limits>

namespace htf {

namespace {
const double kNaN = std::numeric_limits<double>::quiet_NaN();
}

std::vector<double> ema(const std::vector<double>& values, int period) {
    const size_t n = values.size();
    std::vector<double> out(n, kNaN);
    if (period <= 0 || n == 0) {
        return out;
    }
    const double alpha = 2.0 / (static_cast<double>(period) + 1.0);
    double prev = kNaN;
    for (size_t i = 0; i < n; ++i) {
        const double v = values[i];
        if (!std::isfinite(v)) {
            out[i] = prev;
            continue;
        }
        const double next = std::isfinite(prev) ? (alpha * v + (1.0 - alpha) * prev) : v;
        out[i] = next;
        prev = next;
    }
    return out;
}

std::vector<double> true_range(const std::vector<double>& high,
                               const std::vector<double>& low,
                               const std::vector<double>& close) {
    const size_t n = std::min(high.size(), std::min(low.size(), close.size()));
    std::vector<double> out(n, kNaN);
    for (size_t i = 0; i < n; ++i) {
        if (!std::isfinite(high[i]) || !std::isfinite(low[i])) {
            continue;
        }
        double range = std::fabs(high[i] - low[i]);
        if (i > 0 && std::isfinite(close[i - 1])) {
            range = std::max(range, std::fabs(high[i] - close[i - 1]));
            range = std::max(range, std::fabs(low[i] - close[i - 1]));
        }
        out[i] = range;
    }
    return out;
}

std::vector<double> atr(const std::vector<double>& high,
                        const std::vector<double>& low,
                        const std::vector<double>& close,
                        int period) {
    const std::vector<double> tr = true_range(high, low, close);
    const size_t n = tr.size();
    std::vector<double> out(n, kNaN);
    if (period <= 0 || n == 0) {
        return out;
    }
    const double alpha = 1.0 / static_cast<double>(period);
    double prev = kNaN;
    for (size_t i = 0; i < n; ++i) {
        const double v = tr[i];
        if (!std::isfinite(v)) {
            out[i] = prev;
            continue;
        }
        const double next = std::isfinite(prev) ? (alpha * v + (1.0 - alpha) * prev) : v;
        out[i] = next;
        prev = next;
    }
    return out;
}

std::vector<double> rolling_max(const std::vector<double>& values, int window) {
    const size_t n = values.size();
    std::vector<double> out(n, kNaN);
    if (window <= 0) {
        return out;
    }
    for (size_t i = 0; i < n; ++i) {
        const size_t start = (i + 1 > static_cast<size_t>(window)) ? (i + 1 - static_cast<size_t>(window)) : 0;
        double best = -std::numeric_limits<double>::infinity();
        bool any = false;
        for (size_t j = start; j <= i; ++j) {
            if (values[j] > best) {
                best = values[j];
                any = true;
            }
        }
        if (any) {
            out[i] = best;
        }
    }
    return out;
}

std::vector<double> rolling_min(const std::vector<double>& values, int window) {
    const size_t n = values.size();
    std::vector<double> out(n, kNaN);
    if (window <= 0) {
        return out;
    }
    for (size_t i = 0; i < n; ++i) {
        const size_t start = (i + 1 > static_cast<size_t>(window)) ? (i + 1 - static_cast<size_t>(window)) : 0;
        double best = std::numeric_limits<double>::infinity();
        bool any = false;
        for (size_t j = start; j <= i; ++j) {
            if (values[j] < best) {
                best = values[j];
                any = true;
            }
        }
        if (any) {
            out[i] = best;
        }
    }
    return out;
}

std::vector<double> rolling_mean(const std::vector<double>& values, int window, int min_periods) {
    const size_t n = values.size();
    std::vector<double> out(n, kNaN);
    if (window <= 0) {
        return out;
    }
    const int need = std::max(1, std::min(min_periods, window));
    double sum = 0.0;
    for (size_t i = 0; i < n; ++i) {
        sum += values[i];
        if (i >= static_cast<size_t>(window)) {
            sum -= values[i - static_cast<size_t>(window)];
        }
        const size_t count = std::min(i + 1, static_cast<size_t>(window));
        if (count >= static_cast<size_t>(need)) {
            out[i] = sum / static_cast<double>(count);
        }
    }
    return out;
}

void detect_swings(const std::vector<double>& high,
                   const std::vector<double>& low,
                   int lookback,
                   std::vector<int>& out_highs,
                   std::vector<int>& out_lows) {
    out_highs.clear();
    out_lows.clear();
    const size_t n = std::min(high.size(), low.size());
    if (lookback < 1 || n < static_cast<size_t>(2 * lookback + 1)) {
        return;
    }
    const int lb = lookback;
    for (int center = lb; center <= static_cast<int>(n) - 1 - lb; ++center) {
        const double h_center = high[static_cast<size_t>(center)];
        const double l_center = low[static_cast<size_t>(center)];
        if (!std::isfinite(h_center) || !std::isfinite(l_center)) {
            continue;
        }
        bool high_extreme = true;
        bool low_extreme = true;
        for (int j = center - lb; j <= center + lb; ++j) {
            if (j == center) {
                continue;
            }
            const double hj = high[static_cast<size_t>(j)];
            const double lj = low[static_cast<size_t>(j)];
            if (!std::isfinite(hj) || !std::isfinite(lj)) {
                high_extreme = false;
                low_extreme = false;
                break;
            }
            if (hj >= h_center) {
                high_extreme = false;
            }
            if (lj <= l_center) {
                low_extreme = false;
            }
            if (!high_extreme && !low_extreme) {
                break;
            }
        }
        if (high_extreme) {
            out_highs.push_back(center);
        }
        if (low_extreme) {
            out_lows.push_back(center);
        }
    }
}

std::vector<RawFvg> detect_fvg(const std::vector<double>& high,
                               const std::vector<double>& low,
                               double min_size_pct) {
    std::vector<RawFvg> out;
    const size_t n = std::min(high.size(), low.size());
    if (n < 3) {
        return out;
    }
    for (size_t i = 2; i < n; ++i) {
        if (low[i] > high[i - 2] && std::isfinite(low[i]) && std::isfinite(high[i - 2])) {
            const double bottom = high[i - 2];
            const double top = low[i];
            if (bottom > 0.0) {
                const double size_pct = (top - bottom) / bottom * 100.0;
                if (size_pct >= min_size_pct) {
                    out.push_back(RawFvg{static_cast<int>(i), 1, top, bottom});
                }
            }
        } else if (high[i] < low[i - 2] && std::isfinite(high[i]) && std::isfinite(low[i - 2])) {
            const double top = low[i - 2];
            const double bottom = high[i];
            if (top > 0.0) {
                const double size_pct = (top - bottom) / top * 100.0;
                if (size_pct >= min_size_pct) {
                    out.push_back(RawFvg{static_cast<int>(i), -1, top, bottom});
                }
            }
        }
    }
    return out;
}

}  // namespace htf
