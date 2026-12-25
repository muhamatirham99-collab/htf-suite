// ATR-based backtest engine and performance metrics (C++17).
#pragma once

#include <map>
#include <string>
#include <vector>

namespace htf {

constexpr int EXIT_TARGET = 1;
constexpr int EXIT_STOP = 2;
constexpr int EXIT_TIMEOUT = 3;
constexpr int EXIT_SIGNAL_FLIP = 4;
constexpr int EXIT_EOD = 5;

/// Human-readable exit reason (`target`, `stop`, `timeout`, `signal_flip`, `eod`).
const char* exit_reason_name(int exit_code);

struct BacktestParams {
    double initial_equity = 10000.0;
    double risk_per_trade = 0.01;
    double fee_pct = 0.0004;
    double slippage_pct = 0.0002;
    double stop_atr_mult = 1.5;
    double target_r_mult = 2.0;
    int max_bars_in_trade = 40;
};

struct Trade {
    int entry_index = 0;
    int exit_index = 0;
    int direction = 1;  // +1 long, -1 short
    double entry_price = 0.0;
    double exit_price = 0.0;
    double stop = 0.0;
    double target = 0.0;
    double size = 0.0;
    double pnl = 0.0;
    double r_multiple = 0.0;
    int bars_held = 0;
    int exit_code = EXIT_EOD;
    double fees = 0.0;
};

struct BacktestResult {
    std::vector<Trade> trades;
    std::vector<double> equity_curve;
    double final_equity = 0.0;
};

/// Run the ATR backtest. Same semantics as the Python reference and Rust engine:
/// * a signal on bar `i` (1 long, -1 short) enters at the open of bar `i + 1`
///   with adverse slippage;
/// * stop = entry -/+ stop_atr_mult * ATR[i]; target = entry +/- target_r_mult * stop_distance;
/// * inside a bar the stop is checked before the target (conservative);
/// * gaps through a level fill at the open;
/// * fees are charged on both sides;
/// * an opposite signal closes at the next open and reverses;
/// * positions time out after `max_bars_in_trade` bars and close at the last bar.
BacktestResult run_backtest(const std::vector<double>& opens,
                            const std::vector<double>& highs,
                            const std::vector<double>& lows,
                            const std::vector<double>& closes,
                            const std::vector<double>& atr,
                            const std::vector<int>& signals,
                            const BacktestParams& params);

struct Stats {
    int n_trades = 0;
    int n_wins = 0;
    int n_losses = 0;
    double win_rate = 0.0;
    double profit_factor = 0.0;
    double net_pnl = 0.0;
    double net_pnl_pct = 0.0;
    double avg_r = 0.0;
    double expectancy = 0.0;
    double avg_win = 0.0;
    double avg_loss = 0.0;
    double gross_profit = 0.0;
    double gross_loss = 0.0;
    double fees_paid = 0.0;
    double max_drawdown_pct = 0.0;
    double max_drawdown_abs = 0.0;
    double sharpe = 0.0;
    double sortino = 0.0;
    double calmar = 0.0;
    double recovery_factor = 0.0;
    double final_equity = 0.0;
    double initial_equity = 0.0;
    double avg_bars_held = 0.0;
    std::map<std::string, int> exit_reasons;
};

/// Compute summary statistics. `bars_per_year` annualises Sharpe/Sortino.
Stats compute_stats(const std::vector<Trade>& trades,
                    const std::vector<double>& equity_curve,
                    double initial_equity,
                    double bars_per_year);

}  // namespace htf
