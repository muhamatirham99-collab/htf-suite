"""Tests for the ATR-based backtest engine."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from htf_suite import Backtest, Config, run_backtest
from htf_suite.types import Signal


def _bars(rows, atr=1.0):
    """Build a frame from (open, high, low, close) tuples with constant ATR."""

    n = len(rows)
    df = pd.DataFrame(rows, columns=["open", "high", "low", "close"])
    df.insert(0, "timestamp", pd.date_range("2024-01-01", periods=n, freq="15min", tz="UTC"))
    df["volume"] = 10.0
    df["atr"] = atr
    return df


def _cfg(**overrides):
    base = dict(
        ltf="15min", htf="4h", verbose=False, use_rust=False, cooldown_bars=0,
        confluence_threshold=0.5, atr_period=14, stop_atr_mult=1.0, target_r_mult=2.0,
        max_bars_in_trade=10, initial_equity=10_000.0, risk_per_trade=0.01,
        fee_pct=0.0, slippage_pct=0.0,
    )
    base.update(overrides)
    return Config(**base)


def _sig(index, direction):
    ts = pd.Timestamp("2024-01-01", tz="UTC") + pd.Timedelta(minutes=15 * index)
    return Signal(index=index, timestamp=ts, direction=direction, score=0.9 if direction == "long" else -0.9)


def test_long_target_hit_full_accounting():
    df = _bars(
        [
            (100.0, 101.0, 99.0, 100.0),   # signal bar 0
            (100.0, 101.0, 99.5, 100.5),   # entry bar 1 at open 100
            (100.5, 102.5, 100.0, 102.0),  # target 102 hit at bar 2
            (102.0, 102.2, 101.5, 102.1),
            (102.1, 102.3, 101.9, 102.2),
        ]
    )
    res = run_backtest(df, _cfg(), signals=[_sig(0, "long")])
    assert res["signals_used"] == 1
    assert len(res["trades"]) == 1
    t = res["trades"][0]
    assert t.direction == "long"
    assert t.entry_index == 1 and t.exit_index == 2
    assert t.entry_price == pytest.approx(100.0)
    assert t.exit_price == pytest.approx(102.0)
    assert t.stop == pytest.approx(99.0) and t.target == pytest.approx(102.0)
    assert t.size == pytest.approx(100.0)  # 10000 * 1% / 1.0 ATR
    assert t.pnl == pytest.approx(200.0)
    assert t.r_multiple == pytest.approx(2.0)
    assert t.exit_reason == "target" and t.bars_held == 1 and t.fees == 0.0
    assert res["final_equity"] == pytest.approx(10_200.0)
    curve = res["equity_curve"]
    assert len(curve) == len(df)
    assert curve[0] == pytest.approx(10_000.0)
    assert curve[1] == pytest.approx(10_050.0)  # mark-to-market at close 100.5
    assert (curve[2:] == pytest.approx(10_200.0))
    assert res["trades"] is not None and isinstance(res["initial_equity"], float)


def test_long_stop_hit_and_stop_first_conservatism():
    # Bar 2 touches both target (102) and stop (99) -> conservative stop wins.
    df = _bars(
        [
            (100.0, 100.5, 99.5, 100.0),
            (100.0, 100.5, 99.5, 100.2),
            (100.2, 103.0, 98.0, 102.5),
            (102.0, 102.2, 101.8, 102.0),
        ]
    )
    res = run_backtest(df, _cfg(), signals=[_sig(0, "long")])
    t = res["trades"][0]
    assert t.exit_reason == "stop"
    assert t.exit_price == pytest.approx(99.0)
    assert t.pnl == pytest.approx(-100.0)
    assert t.r_multiple == pytest.approx(-1.0)
    assert res["final_equity"] == pytest.approx(9_900.0)
    assert len(res["trades"]) == 1


def test_short_target_hit():
    df = _bars(
        [
            (100.0, 100.5, 99.5, 100.0),
            (100.0, 100.5, 99.5, 99.8),
            (99.8, 100.0, 97.5, 97.8),
            (97.8, 98.0, 97.5, 97.7),
        ]
    )
    res = run_backtest(df, _cfg(), signals=[_sig(0, "short")])
    t = res["trades"][0]
    assert t.direction == "short"
    assert t.entry_price == pytest.approx(100.0)
    assert t.stop == pytest.approx(101.0) and t.target == pytest.approx(98.0)
    assert t.exit_reason == "target" and t.exit_price == pytest.approx(98.0)
    assert t.pnl == pytest.approx(200.0) and t.r_multiple == pytest.approx(2.0)
    assert res["final_equity"] == pytest.approx(10_200.0)


def test_gap_through_stop_fills_at_open():
    df = _bars(
        [
            (100.0, 100.5, 99.5, 100.0),
            (100.0, 100.5, 99.5, 100.1),
            (97.5, 98.5, 97.0, 98.0),  # opens below long stop 99.0
            (98.0, 98.2, 97.8, 98.1),
        ]
    )
    res = run_backtest(df, _cfg(), signals=[_sig(0, "long")])
    t = res["trades"][0]
    assert t.exit_reason == "stop"
    assert t.exit_price == pytest.approx(97.5)  # gap fill, worse than stop level
    assert t.pnl == pytest.approx(-250.0)
    assert t.r_multiple == pytest.approx(-2.5)


def test_timeout_and_eod_exits():
    flat = [(100.0, 100.4, 99.6, 100.1), (100.1, 100.5, 99.7, 100.2), (100.2, 100.6, 99.8, 100.2),
            (100.2, 100.5, 99.8, 100.1), (100.1, 100.4, 99.7, 100.0)]
    # max_bars_in_trade=2: entry at bar 1, exit at bar 3 close because 3-1 >= 2.
    res = run_backtest(_bars(flat), _cfg(max_bars_in_trade=2), signals=[_sig(0, "long")])
    t = res["trades"][0]
    assert t.entry_index == 1 and t.exit_index == 3
    assert t.exit_reason == "timeout" and t.bars_held == 2
    assert t.exit_price == pytest.approx(flat[3][3])
    # With a long timeout the position is closed at the end of data.
    res2 = run_backtest(_bars(flat), _cfg(max_bars_in_trade=50), signals=[_sig(0, "long")])
    t2 = res2["trades"][0]
    assert t2.entry_index == 1 and t2.exit_index == 4
    assert t2.exit_reason == "eod"
    assert t2.exit_price == pytest.approx(flat[4][3])
    assert res2["final_equity"] == pytest.approx(10_000.0 + (flat[4][3] - flat[1][0]) * 100.0)


def test_signal_flip_closes_and_reverses_at_next_open():
    df = _bars(
        [
            (100.0, 100.5, 99.5, 100.0),
            (100.0, 100.5, 99.5, 100.1),   # long entry at 100
            (100.1, 100.5, 99.6, 100.4),   # short signal at close, no exit level hit
            (100.6, 100.8, 100.2, 100.3),  # exit long at open 100.6, enter short at 100.6
            (100.3, 100.5, 99.9, 100.0),
            (100.0, 100.2, 99.7, 99.8),    # final bar -> eod for the short
        ]
    )
    cfg = _cfg(stop_atr_mult=10.0, target_r_mult=2.0, max_bars_in_trade=50)
    res = run_backtest(df, cfg, signals=[_sig(0, "long"), _sig(2, "short")])
    assert len(res["trades"]) == 2
    first, second = res["trades"]
    assert first.direction == "long" and first.exit_reason == "signal_flip"
    assert first.entry_index == 1 and first.exit_index == 3
    assert first.entry_price == pytest.approx(100.0) and first.exit_price == pytest.approx(100.6)
    # stop_atr_mult=10 -> stop distance 10, so risk 100 USD buys 10 units.
    assert first.pnl == pytest.approx(6.0)
    assert first.r_multiple == pytest.approx(0.06)
    assert second.direction == "short"
    assert second.entry_index == 3 and second.exit_index == 5
    assert second.entry_price == pytest.approx(100.6)
    assert second.exit_reason == "eod"
    assert res["signals_used"] == 2


def test_fees_and_slippage_applied_both_sides():
    df = _bars(
        [
            (100.0, 100.5, 99.5, 100.0),
            (100.0, 100.5, 99.5, 100.2),
            (100.2, 103.0, 100.0, 102.0),
            (102.0, 102.2, 101.8, 102.0),
        ]
    )
    cfg = _cfg(fee_pct=0.001, slippage_pct=0.001)
    res = run_backtest(df, cfg, signals=[_sig(0, "long")])
    t = res["trades"][0]
    # Entry at open * (1 + slip); raw target = entry + 2 * 1 ATR; exit at target * (1 - slip).
    entry = 100.0 * 1.001
    target_raw = entry + 2.0
    exit_price = target_raw * 0.999
    size = (10_000.0 * 0.01) / 1.0
    fees = entry * size * 0.001 + exit_price * size * 0.001
    pnl = (exit_price - entry) * size - fees
    assert t.entry_price == pytest.approx(entry)
    assert t.exit_price == pytest.approx(exit_price)
    assert t.size == pytest.approx(size)
    assert t.fees == pytest.approx(fees)
    assert t.pnl == pytest.approx(pnl)
    assert res["final_equity"] == pytest.approx(10_000.0 + pnl)
    assert t.r_multiple == pytest.approx(pnl / 100.0)


def test_equity_ruin_stops_trading():
    # Risk 100% of equity with a losing trade -> equity 0 and no further entries.
    df = _bars(
        [
            (100.0, 100.5, 99.5, 100.0),
            (100.0, 100.5, 99.5, 99.8),
            (99.8, 100.0, 98.0, 98.2),
            (98.2, 98.4, 98.0, 98.3),
            (98.3, 101.0, 98.2, 100.5),
            (100.5, 100.8, 100.2, 100.6),
        ]
    )
    cfg = _cfg(risk_per_trade=1.0, stop_atr_mult=1.0, fee_pct=0.0, slippage_pct=0.0)
    res = run_backtest(df, cfg, signals=[_sig(0, "long"), _sig(4, "long")])
    assert len(res["trades"]) == 1
    assert res["final_equity"] == pytest.approx(0.0)
    assert res["equity_curve"][-1] == pytest.approx(0.0)


def test_no_signals_and_missing_atr_entries_are_ignored():
    df = _bars([(100.0, 100.5, 99.5, 100.0)] * 5)
    res = run_backtest(df, _cfg(), signals=[])
    assert res["trades"] == [] and res["signals_used"] == 0
    assert res["final_equity"] == pytest.approx(10_000.0)
    # ATR NaN on the signal bar blocks the entry safely.
    no_atr = _bars([(100.0, 100.5, 99.5, 100.0)] * 5)
    no_atr.loc[0, "atr"] = np.nan
    res2 = run_backtest(no_atr, _cfg(), signals=[_sig(0, "long")])
    assert res2["trades"] == [] and res2["final_equity"] == pytest.approx(10_000.0)


def test_signals_read_from_dataframe_columns_when_not_passed():
    df = _bars(
        [
            (100.0, 101.0, 99.0, 100.0),
            (100.0, 101.0, 99.5, 100.5),
            (100.5, 102.5, 100.0, 102.0),
        ]
    )
    df["long_signal"] = [True, False, False]
    df["short_signal"] = [False, False, False]
    res = Backtest(_cfg()).run(df)
    assert len(res["trades"]) == 1 and res["trades"][0].exit_reason == "target"
    with pytest.raises(ValueError, match="no signals"):
        Backtest(_cfg()).run(df[["timestamp", "open", "high", "low", "close", "volume", "atr"]])


def test_pipeline_trades_invariants(pipeline_result):
    cfg = pipeline_result["config"]
    trades = pipeline_result["trades"]
    df = pipeline_result["df_signals"]
    assert len(trades) == pipeline_result["summary"]["n_trades"]
    assert trades, "expected the synthetic demo to generate trades"
    for t in trades:
        # Entry fills at the open of the bar after the signal; an immediate
        # intrabar stop/target on the entry bar itself is possible.
        assert t.exit_index >= t.entry_index >= 1
        assert df["timestamp"].iloc[t.entry_index - 1] < df["timestamp"].iloc[t.entry_index]
        assert t.exit_reason in {"target", "stop", "timeout", "signal_flip", "eod"}
        assert t.bars_held == t.exit_index - t.entry_index
        assert t.bars_held <= int(cfg["max_bars_in_trade"]) or t.exit_reason in {"signal_flip", "eod"}
        if t.exit_reason == "target":
            assert t.r_multiple > 0
            assert t.pnl > 0
        if t.exit_reason == "stop":
            assert t.r_multiple < 0
            assert t.pnl < 0
        if t.direction == "long":
            assert t.stop < t.target
        else:
            assert t.stop > t.target
        # Entries always follow a signal on the previous bar.
        prev = df["signal"].iloc[t.entry_index - 1]
        assert prev == t.direction
    # Trades never overlap.
    for a, b in zip(trades, trades[1:]):
        assert b.entry_index >= a.exit_index
