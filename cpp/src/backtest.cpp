#include "backtest.hpp"

#include <algorithm>
#include <cmath>
#include <limits>

namespace htf {

const char* exit_reason_name(int exit_code) {
    switch (exit_code) {
        case EXIT_TARGET: return "target";
        case EXIT_STOP: return "stop";
        case EXIT_TIMEOUT: return "timeout";
        case EXIT_SIGNAL_FLIP: return "signal_flip";
        case EXIT_EOD: return "eod";
        default: return "unknown";
    }
}

namespace {
inline double exit_fill(double raw, int direction, double slippage) {
    return direction > 0 ? raw * (1.0 - slippage) : raw * (1.0 + slippage);
}
}  // namespace

BacktestResult run_backtest(const std::vector<double>& opens,
                            const std::vector<double>& highs,
                            const std::vector<double>& lows,
                            const std::vector<double>& closes,
                            const std::vector<double>& atr,
                            const std::vector<int>& signals,
                            const BacktestParams& params) {
    BacktestResult result;
    const int n = static_cast<int>(std::min(opens.size(), std::min(highs.size(), std::min(lows.size(), closes.size()))));
    result.equity_curve.assign(static_cast<size_t>(std::max(n, 0)), params.initial_equity);
    result.final_equity = params.initial_equity;
    if (n <= 0) {
        return result;
    }

    const double slip = std::max(0.0, params.slippage_pct);
    const double fee = std::max(0.0, params.fee_pct);
    double equity = params.initial_equity;
    int filled_until = 0;
    int i = 0;

    auto signal_at = [&signals](int idx) -> int {
        if (idx < 0 || idx >= static_cast<int>(signals.size())) {
            return 0;
        }
        return signals[static_cast<size_t>(idx)];
    };
    auto atr_at = [&atr](int idx) -> double {
        if (idx < 0 || idx >= static_cast<int>(atr.size())) {
            return std::numeric_limits<double>::quiet_NaN();
        }
        return atr[static_cast<size_t>(idx)];
    };

    while (i + 1 < n) {
        if (equity <= 0.0) {
            break;
        }
        const int sig = signal_at(i);
        if (sig == 0) {
            ++i;
            continue;
        }
        const double atr_signal = atr_at(i);
        if (!std::isfinite(atr_signal) || atr_signal <= 0.0) {
            ++i;
            continue;
        }
        const int entry_index = i + 1;
        if (!std::isfinite(opens[entry_index]) || !std::isfinite(highs[entry_index]) ||
            !std::isfinite(lows[entry_index]) || !std::isfinite(closes[entry_index])) {
            ++i;
            continue;
        }
        const int direction = sig > 0 ? 1 : -1;
        const double entry_price = direction > 0 ? opens[entry_index] * (1.0 + slip)
                                                 : opens[entry_index] * (1.0 - slip);
        const double stop_distance = params.stop_atr_mult * atr_signal;
        if (!(stop_distance > 0.0) || !std::isfinite(stop_distance)) {
            ++i;
            continue;
        }
        const double stop = direction > 0 ? entry_price - stop_distance
                                          : entry_price + stop_distance;
        const double target = direction > 0 ? entry_price + params.target_r_mult * stop_distance
                                            : entry_price - params.target_r_mult * stop_distance;
        const double size = equity * params.risk_per_trade / stop_distance;
        if (!(size > 0.0) || !std::isfinite(size)) {
            ++i;
            continue;
        }
        const double entry_fee = entry_price * size * fee;

        int exit_index = n - 1;
        double raw_exit = closes[n - 1];
        int exit_code = EXIT_EOD;
        bool resolved = false;

        for (int j = entry_index; j < n; ++j) {
            if (!std::isfinite(highs[j]) || !std::isfinite(lows[j])) {
                continue;
            }
            const double open_j = std::isfinite(opens[j]) ? opens[j] : closes[j];

            // 1) Protective stop first (conservative when both levels trade).
            if (direction > 0) {
                if (std::isfinite(open_j) && open_j <= stop) {
                    exit_index = j; raw_exit = open_j; exit_code = EXIT_STOP; resolved = true; break;
                }
                if (lows[j] <= stop) {
                    exit_index = j; raw_exit = stop; exit_code = EXIT_STOP; resolved = true; break;
                }
                if (std::isfinite(open_j) && open_j >= target) {
                    exit_index = j; raw_exit = open_j; exit_code = EXIT_TARGET; resolved = true; break;
                }
                if (highs[j] >= target) {
                    exit_index = j; raw_exit = target; exit_code = EXIT_TARGET; resolved = true; break;
                }
            } else {
                if (std::isfinite(open_j) && open_j >= stop) {
                    exit_index = j; raw_exit = open_j; exit_code = EXIT_STOP; resolved = true; break;
                }
                if (highs[j] >= stop) {
                    exit_index = j; raw_exit = stop; exit_code = EXIT_STOP; resolved = true; break;
                }
                if (std::isfinite(open_j) && open_j <= target) {
                    exit_index = j; raw_exit = open_j; exit_code = EXIT_TARGET; resolved = true; break;
                }
                if (lows[j] <= target) {
                    exit_index = j; raw_exit = target; exit_code = EXIT_TARGET; resolved = true; break;
                }
            }

            // 2) Time stop: close at market after max_bars_in_trade bars.
            if ((j - entry_index) >= params.max_bars_in_trade) {
                exit_index = j;
                raw_exit = closes[j];
                exit_code = EXIT_TIMEOUT;
                resolved = true;
                break;
            }

            // 3) Opposite signal closes and reverses at the next open.
            const int next_sig = signal_at(j);
            if (next_sig != 0 && ((next_sig > 0) != (direction > 0)) && j + 1 < n) {
                if (std::isfinite(opens[j + 1])) {
                    exit_index = j + 1;
                    raw_exit = opens[j + 1];
                    exit_code = EXIT_SIGNAL_FLIP;
                    resolved = true;
                    break;
                }
            }
        }

        if (!resolved) {
            exit_index = n - 1;
            raw_exit = closes[n - 1];
            exit_code = EXIT_EOD;
        }
        if (!std::isfinite(raw_exit)) {
            raw_exit = entry_price;
        }
        const double exit_price = exit_fill(raw_exit, direction, slip);
        const double exit_fee = exit_price * size * fee;
        const double gross = static_cast<double>(direction) * (exit_price - entry_price) * size;
        const double fees = entry_fee + exit_fee;
        const double pnl = gross - fees;
        const double r_multiple = (stop_distance * size > 0.0) ? (pnl / (stop_distance * size)) : 0.0;

        // Fill equity for bars between the previous exit and this entry.
        for (int k = filled_until; k < entry_index; ++k) {
            result.equity_curve[static_cast<size_t>(k)] = equity;
        }
        const double equity_before = equity;
        for (int j = entry_index; j < exit_index; ++j) {
            result.equity_curve[static_cast<size_t>(j)] =
                std::isfinite(closes[j])
                    ? equity_before + static_cast<double>(direction) * (closes[j] - entry_price) * size
                    : equity_before;
        }
        equity = equity_before + pnl;
        result.equity_curve[static_cast<size_t>(exit_index)] = equity;
        filled_until = exit_index + 1;

        Trade trade;
        trade.entry_index = entry_index;
        trade.exit_index = exit_index;
        trade.direction = direction;
        trade.entry_price = entry_price;
        trade.exit_price = exit_price;
        trade.stop = stop;
        trade.target = target;
        trade.size = size;
        trade.pnl = pnl;
        trade.r_multiple = r_multiple;
        trade.bars_held = exit_index - entry_index;
        trade.exit_code = exit_code;
        trade.fees = fees;
        result.trades.push_back(trade);

        i = (exit_code == EXIT_SIGNAL_FLIP && exit_index > 0) ? exit_index - 1 : exit_index;
    }

    for (int k = filled_until; k < n; ++k) {
        result.equity_curve[static_cast<size_t>(k)] = equity;
    }
    result.final_equity = result.equity_curve.back();
    return result;
}

Stats compute_stats(const std::vector<Trade>& trades,
                    const std::vector<double>& equity_curve,
                    double initial_equity,
                    double bars_per_year) {
    Stats s;
    s.initial_equity = initial_equity;
    s.n_trades = static_cast<int>(trades.size());

    double sum_r = 0.0;
    double sum_bars = 0.0;
    for (const Trade& t : trades) {
        sum_r += t.r_multiple;
        sum_bars += static_cast<double>(t.bars_held);
        s.fees_paid += t.fees;
        s.net_pnl += t.pnl;
        if (t.pnl > 0.0) {
            s.n_wins += 1;
            s.gross_profit += t.pnl;
        } else if (t.pnl < 0.0) {
            s.n_losses += 1;
            s.gross_loss += -t.pnl;
        }
        s.exit_reasons[exit_reason_name(t.exit_code)] += 1;
    }
    if (s.n_trades > 0) {
        s.win_rate = static_cast<double>(s.n_wins) / static_cast<double>(s.n_trades);
        s.avg_r = sum_r / static_cast<double>(s.n_trades);
        s.expectancy = s.net_pnl / static_cast<double>(s.n_trades);
        s.avg_bars_held = sum_bars / static_cast<double>(s.n_trades);
    }
    if (s.n_wins > 0) {
        s.avg_win = s.gross_profit / static_cast<double>(s.n_wins);
    }
    if (s.n_losses > 0) {
        s.avg_loss = s.gross_loss / static_cast<double>(s.n_losses);
    }
    if (s.gross_loss > 0.0) {
        s.profit_factor = s.gross_profit / s.gross_loss;
    } else if (s.gross_profit > 0.0) {
        s.profit_factor = std::numeric_limits<double>::infinity();
    } else {
        s.profit_factor = 0.0;
    }
    s.net_pnl_pct = initial_equity > 0.0 ? s.net_pnl / initial_equity * 100.0 : 0.0;

    // Equity curve analytics.
    s.final_equity = equity_curve.empty() ? initial_equity + s.net_pnl : equity_curve.back();
    if (!equity_curve.empty()) {
        double peak = equity_curve.front();
        double best_abs = 0.0;
        double worst_pct = 0.0;
        std::vector<double> returns;
        returns.reserve(equity_curve.size());
        for (size_t idx = 0; idx < equity_curve.size(); ++idx) {
            const double eq = equity_curve[idx];
            if (eq > peak) {
                peak = eq;
            }
            const double dd_abs = peak - eq;
            if (dd_abs > best_abs) {
                best_abs = dd_abs;
            }
            if (peak > 0.0) {
                const double dd_pct = (eq - peak) / peak * 100.0;
                if (dd_pct < worst_pct) {
                    worst_pct = dd_pct;
                }
            }
            if (idx > 0 && equity_curve[idx - 1] > 0.0) {
                returns.push_back((eq - equity_curve[idx - 1]) / equity_curve[idx - 1]);
            }
        }
        s.max_drawdown_abs = best_abs;
        s.max_drawdown_pct = worst_pct;

        if (returns.size() > 1) {
            double mean = 0.0;
            for (double r : returns) {
                mean += r;
            }
            mean /= static_cast<double>(returns.size());
            double var = 0.0;
            double downside_sq = 0.0;
            for (double r : returns) {
                const double d = r - mean;
                var += d * d;
                const double neg = std::min(r, 0.0);
                downside_sq += neg * neg;
            }
            var /= static_cast<double>(returns.size() - 1);
            const double stddev = std::sqrt(var);
            const double downside = std::sqrt(downside_sq / static_cast<double>(returns.size()));
            const double ann = std::sqrt(std::max(bars_per_year, 0.0));
            if (stddev > 0.0) {
                s.sharpe = mean / stddev * ann;
            }
            if (downside > 0.0) {
                s.sortino = mean / downside * ann;
            }
        }
    }
    s.calmar = s.max_drawdown_pct != 0.0 ? s.net_pnl_pct / std::fabs(s.max_drawdown_pct) : 0.0;
    s.recovery_factor = s.max_drawdown_abs > 0.0 ? s.net_pnl / s.max_drawdown_abs : 0.0;
    return s;
}

}  // namespace htf
