"""Tests for liquidity pools, sweeps and sweep factors."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from htf_suite.liquidity import cluster_liquidity, detect_sweeps, sweep_factor_series
from htf_suite.types import LiquidityLevel, Sweep, Swing


def _swing(index, price, kind, confirmed_at):
    return Swing(
        index=index,
        timestamp=pd.Timestamp("2024-01-01", tz="UTC") + pd.Timedelta(minutes=15 * index),
        price=price, kind=kind, confirmed_at=confirmed_at,
    )


def _frame(highs, lows, closes):
    n = len(highs)
    return pd.DataFrame(
        {
            "timestamp": pd.date_range("2024-01-01", periods=n, freq="15min", tz="UTC"),
            "open": closes, "high": highs, "low": lows, "close": closes, "volume": np.ones(n),
        }
    )


def test_cluster_liquidity_equal_highs():
    swings = [
        _swing(2, 100.00, "high", 4),
        _swing(5, 100.05, "high", 8),
        _swing(8, 100.02, "high", 11),
        _swing(3, 99.0, "low", 5),
        _swing(6, 99.03, "low", 8),
    ]
    levels = cluster_liquidity(swings, tolerance_pct=0.10, min_touches=2)
    buys = [lv for lv in levels if lv.side == "buy"]
    sells = [lv for lv in levels if lv.side == "sell"]
    assert len(buys) == 1 and len(sells) == 1
    buy = buys[0]
    assert buy.price == pytest.approx(100.00)  # anchored at first swing price
    assert buy.touches == 3
    assert buy.first_index == 2 and buy.last_index == 8
    # Confirmed at the bar the second touch is confirmed, never earlier.
    assert buy.confirmed_at == 8
    sell = sells[0]
    assert sell.price == pytest.approx(99.0)
    assert sell.touches == 2 and sell.confirmed_at == 8


def test_cluster_tolerance_and_min_touches():
    swings = [_swing(2, 100.0, "high", 4), _swing(5, 101.5, "high", 7)]
    # 1.5% apart with 0.1% tolerance -> separate pools, each only 1 touch.
    assert cluster_liquidity(swings, tolerance_pct=0.10, min_touches=2) == []
    levels = cluster_liquidity(swings, tolerance_pct=2.0, min_touches=2)
    assert len(levels) == 1 and levels[0].touches == 2
    # min_touches is clamped to at least 2 so a single swing never forms a pool.
    assert cluster_liquidity(swings, tolerance_pct=0.10, min_touches=1) == []
    # Negative tolerance is clamped to zero: distinct prices do not merge.
    assert cluster_liquidity(swings, tolerance_pct=-5.0, min_touches=2) == []


def test_cluster_later_touch_does_not_move_level():
    early = [_swing(2, 100.0, "high", 4), _swing(5, 100.05, "high", 8)]
    full = early + [_swing(9, 100.09, "high", 12), _swing(15, 100.01, "high", 18)]
    a = cluster_liquidity(early, tolerance_pct=0.10)
    b = cluster_liquidity(full, tolerance_pct=0.10)
    assert len(a) == len(b) == 1
    assert a[0].price == b[0].price == pytest.approx(100.0)
    assert a[0].confirmed_at == b[0].confirmed_at == 8
    assert b[0].touches == 4 and b[0].last_index == 15


def test_buy_side_sweep_requires_wick_and_reclaim():
    df = _frame(
        highs=[100.2, 99.9, 101.0, 102.0, 100.4, 100.5],
        lows=[99.0, 98.8, 99.5, 99.8, 99.6, 99.7],
        closes=[99.8, 99.5, 99.7, 99.5, 100.1, 100.2],
    )
    # The level is confirmed at bar 1 (high 99.9, no breach). Bar 2 wicks above
    # 100 (high 101.0) but closes 99.7 < 100 -> sweep. Bar 3 trades above 100
    # without reclaiming, but the pool is already spent (swept at most once).
    level = LiquidityLevel(price=100.0, touches=2, first_index=0, last_index=1, side="buy", confirmed_at=1)
    sweeps = detect_sweeps(df, [level])
    assert len(sweeps) == 1
    sw = sweeps[0]
    assert sw.index == 2 and sw.side == "buy"
    assert sw.level == 100.0 and sw.wick_extreme == 101.0 and sw.close == 99.7
    assert sw.reclaimed is True
    assert level.swept is True and level.swept_at == 2


def test_sell_side_sweep_and_no_double_sweep():
    df = _frame(
        highs=[101.0, 100.5, 100.2, 100.4, 100.3],
        lows=[99.8, 99.4, 98.5, 98.9, 98.0],
        closes=[100.2, 100.1, 99.5, 100.2, 98.2],
    )
    # Bar 2: low 98.5 < 99.0 but close 99.5 > 99 -> sell-side sweep.
    # Bar 4: low 98.0 < 99 but close 98.2 < 99 -> breakdown, no reclaim.
    level = LiquidityLevel(price=99.0, touches=2, first_index=0, last_index=1, side="sell", confirmed_at=1)
    sweeps = detect_sweeps(df, [level])
    assert len(sweeps) == 1
    sw = sweeps[0]
    assert sw.index == 2 and sw.side == "sell"
    assert sw.wick_extreme == 98.5 and sw.close == 99.5
    assert level.swept is True and level.swept_at == 2
    # A sweep discovered once stays at that bar even with more data appended.
    assert len(detect_sweeps(df.iloc[:4], [LiquidityLevel(**{**level.__dict__, "swept": False, "swept_at": None})])) == 1


def test_sweeps_ignore_bars_before_confirmation():
    df = _frame(highs=[101.0, 100.0, 99.5], lows=[98.0, 99.0, 99.0], closes=[99.5, 99.5, 99.5])
    level = LiquidityLevel(price=100.0, touches=2, first_index=0, last_index=1, side="buy", confirmed_at=2)
    assert detect_sweeps(df, [level]) == []


def test_sweep_factor_series_sides_and_expiry():
    ts = pd.Timestamp("2024-01-01", tz="UTC")
    sweeps = [
        Sweep(index=2, timestamp=ts, level=99.0, side="sell", wick_extreme=98.0, close=99.5),
        Sweep(index=10, timestamp=ts, level=101.0, side="buy", wick_extreme=102.0, close=100.5),
    ]
    factor = sweep_factor_series(sweeps, 20, lookback=4)
    # Sell-side sweep: +1 for bars 2..6; buy-side sweep: -1 for bars 10..14.
    for t in range(20):
        expected = 1.0 if 2 <= t <= 6 else (-1.0 if 10 <= t <= 14 else 0.0)
        assert factor[t] == expected, t
    assert list(sweep_factor_series([], 5, lookback=4)) == [0.0] * 5


def test_cluster_tolerance_validation():
    swings = [_swing(2, 100.0, "high", 4), _swing(5, 100.05, "high", 8)]
    # Two touches within 0.1% still form exactly one pool.
    levels = cluster_liquidity(swings, tolerance_pct=0.10, min_touches=2)
    assert len(levels) == 1 and levels[0].touches == 2
