"""Tests for performance statistics."""

from __future__ import annotations

import math

import numpy as np
import pytest

from htf_suite import Config, compute_stats
from htf_suite.metrics import format_stats_table, stats_from_config
from htf_suite.utils import to_jsonable


def _trades():
    return [
        {"pnl": 100.0, "r_multiple": 1.5, "bars_held": 3, "exit_reason": "target", "fees": 1.0},
        {"pnl": -50.0, "r_multiple": -0.5, "bars_held": 2, "exit_reason": "stop", "fees": 1.0},
        {"pnl": -25.0, "r_multiple": -0.25, "bars_held": 4, "exit_reason": "stop", "fees": 1.0},
        {"pnl": 0.0, "r_multiple": 0.0, "bars_held": 1, "exit_reason": "eod", "fees": 1.0},
    ]


def test_core_trade_statistics():
    stats = compute_stats(
        _trades(),
        equity_curve=[10_000.0, 10_100.0, 10_050.0, 10_025.0, 10_025.0],
        initial_equity=10_000.0,
        freq="1D",
    )
    assert stats["n_trades"] == 4
    assert stats["n_wins"] == 1 and stats["n_losses"] == 2
    assert stats["win_rate"] == pytest.approx(0.25)
    assert stats["gross_profit"] == pytest.approx(100.0)
    assert stats["gross_loss"] == pytest.approx(75.0)
    assert stats["profit_factor"] == pytest.approx(100.0 / 75.0)
    assert stats["net_pnl"] == pytest.approx(25.0)
    assert stats["net_pnl_pct"] == pytest.approx(0.25)
    assert stats["avg_r"] == pytest.approx(0.1875)
    assert stats["expectancy"] == pytest.approx(6.25)
    assert stats["avg_win"] == pytest.approx(100.0)
    assert stats["avg_loss"] == pytest.approx(37.5)
    assert stats["fees_paid"] == pytest.approx(4.0)
    assert stats["final_equity"] == pytest.approx(10_025.0)
    assert stats["avg_bars_held"] == pytest.approx(2.5)
    assert stats["exit_reasons"] == {"eod": 1, "stop": 2, "target": 1}
    # Peak 10,100 -> trough 10,025 = -75 => -0.7426% of the peak.
    assert stats["max_drawdown_abs"] == pytest.approx(75.0)
    assert stats["max_drawdown_pct"] == pytest.approx(-75.0 / 10_100.0 * 100.0)
    assert stats["max_drawdown_pct"] < 0
    assert stats["calmar"] == pytest.approx(stats["net_pnl_pct"] / abs(stats["max_drawdown_pct"]))
    assert stats["recovery_factor"] == pytest.approx(25.0 / 75.0)
    # Risk ratios are finite and positive for a rising equity curve.
    assert math.isfinite(stats["sharpe"]) and stats["sharpe"] > 0
    assert math.isfinite(stats["sortino"]) and stats["sortino"] > 0


def test_empty_trades_and_flat_curve():
    stats = compute_stats([], equity_curve=[10_000.0] * 10, initial_equity=10_000.0, freq="1D")
    assert stats["n_trades"] == 0
    assert stats["win_rate"] == 0.0
    assert stats["profit_factor"] == 0.0
    assert stats["net_pnl"] == 0.0 and stats["net_pnl_pct"] == 0.0
    assert stats["avg_r"] == 0.0 and stats["expectancy"] == 0.0
    assert stats["max_drawdown_pct"] == 0.0 and stats["max_drawdown_abs"] == 0.0
    assert stats["sharpe"] == 0.0 and stats["sortino"] == 0.0
    assert stats["calmar"] == 0.0 and stats["recovery_factor"] == 0.0
    assert stats["final_equity"] == pytest.approx(10_000.0)
    assert stats["exit_reasons"] == {}
    # No curve at all falls back to initial equity + realised PnL.
    only = compute_stats([{"pnl": 150.0}], equity_curve=None, initial_equity=5_000.0, freq="15min")
    assert only["final_equity"] == pytest.approx(5_000.0)
    assert only["net_pnl"] == pytest.approx(150.0)


def test_profit_factor_infinity_when_no_losses_and_json_safe():
    trades = [
        {"pnl": 100.0, "r_multiple": 2.0, "bars_held": 5, "exit_reason": "target"},
        {"pnl": 50.0, "r_multiple": 1.0, "bars_held": 3, "exit_reason": "target"},
    ]
    stats = compute_stats(trades, equity_curve=[10_000.0, 10_100.0, 10_150.0], initial_equity=10_000.0)
    assert math.isinf(stats["profit_factor"]) and stats["profit_factor"] > 0
    assert stats["n_losses"] == 0 and stats["win_rate"] == 1.0
    safe = to_jsonable(stats)
    assert safe["profit_factor"] is None  # strict JSON cannot represent Infinity
    assert "∞" in format_stats_table(stats)["Profit factor"]


def test_all_losses_profit_factor_zero():
    trades = [{"pnl": -20.0, "exit_reason": "stop", "r_multiple": -1.0, "bars_held": 2}]
    stats = compute_stats(trades, equity_curve=[10_000.0, 9_980.0], initial_equity=10_000.0, freq="1D")
    assert stats["profit_factor"] == 0.0
    assert stats["win_rate"] == 0.0
    assert stats["net_pnl_pct"] == pytest.approx(-0.2)


def test_stats_from_config_uses_config_equity_and_freq():
    cfg = Config(initial_equity=25_000.0, ltf="1h", htf="4h", verbose=False)
    stats = stats_from_config(
        [{"pnl": 500.0, "exit_reason": "target", "r_multiple": 2.0, "bars_held": 4}],
        [25_000.0, 25_500.0],
        cfg,
    )
    assert stats["initial_equity"] == 25_000.0
    assert stats["final_equity"] == pytest.approx(25_500.0)
    assert stats["net_pnl_pct"] == pytest.approx(2.0)


def test_format_stats_table_fields():
    stats = compute_stats([{"pnl": 10.0, "exit_reason": "target", "r_multiple": 1.0, "bars_held": 1}],
                          [10_000.0, 10_010.0], 10_000.0, freq="1D")
    table = format_stats_table(stats)
    for key in ("Trades", "Win rate", "Profit factor", "Net PnL", "Avg R", "Max DD", "Sharpe", "Sortino",
                "Final equity", "Exit reasons"):
        assert key in table
    assert table["Trades"] == "1"
    assert table["Win rate"] == "100.00%"


def test_drawdown_uses_running_peak():
    curve = [100.0, 120.0, 90.0, 110.0, 60.0, 130.0]
    stats = compute_stats([], equity_curve=curve, initial_equity=100.0, freq="1D")
    # Peak 120 -> trough 60 = -50%; peak 120 -> 110 is -8.33%; absolute max dd = 60 on equity base.
    assert stats["max_drawdown_pct"] == pytest.approx(-50.0)
    assert stats["max_drawdown_abs"] == pytest.approx(60.0)
    assert stats["final_equity"] == pytest.approx(130.0)
    assert stats["net_pnl_pct"] == pytest.approx(30.0)


def test_pipeline_stats_consistent(pipeline_result):
    stats = pipeline_result["stats"]
    trades = pipeline_result["trades"]
    curve = pipeline_result["equity_curve"]
    assert stats["n_trades"] == len(trades)
    assert stats["n_wins"] + stats["n_losses"] <= stats["n_trades"]
    assert stats["final_equity"] == pytest.approx(float(curve[-1]))
    assert stats["max_drawdown_pct"] <= 0.0
    assert stats["net_pnl"] == pytest.approx(stats["final_equity"] - stats["initial_equity"])
    assert sum(stats["exit_reasons"].values()) == len(trades)
    if trades:
        assert stats["n_wins"] == sum(t.pnl > 0 for t in trades)
        assert stats["win_rate"] == pytest.approx(stats["n_wins"] / len(trades))
    json_safe = to_jsonable(stats)
    assert json_safe["profit_factor"] is None or isinstance(json_safe["profit_factor"], float)
