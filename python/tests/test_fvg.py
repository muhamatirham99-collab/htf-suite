"""Tests for Fair Value Gap detection, fill tracking and decay."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from htf_suite import Config
from htf_suite.fvg import active_fvgs, detect_fvg, fvg_factor_series


def _frame(highs, lows):
    n = len(highs)
    highs = np.asarray(highs, dtype=float)
    lows = np.asarray(lows, dtype=float)
    return pd.DataFrame(
        {
            "timestamp": pd.date_range("2024-01-01", periods=n, freq="15min", tz="UTC"),
            "open": (highs + lows) / 2.0, "high": highs, "low": lows,
            "close": (highs + lows) / 2.0, "volume": np.ones(n),
        }
    )


def test_bullish_fvg_detected_with_fill_tracking():
    highs = [10.0, 11.5, 12.0, 11.8, 11.2, 11.5]
    lows = [9.0, 9.8, 11.0, 11.2, 10.7, 9.8]
    # Gap at i=2: low[2]=11.0 > high[0]=10.0; zone [10.0, 11.0] (10%).
    # i=3 low 11.2: no fill. i=4 low 10.7: 30% fill. i=5 low 9.8: full fill.
    gaps = detect_fvg(_frame(highs, lows), min_size_pct=0.05)
    bull = [g for g in gaps if g.direction == "bullish"]
    assert len(bull) == 1
    gap = bull[0]
    assert gap.index == 2
    assert gap.top == pytest.approx(11.0) and gap.bottom == pytest.approx(10.0)
    assert gap.size_pct == pytest.approx(10.0)
    assert gap.filled_pct == pytest.approx(1.0)
    assert gap.filled_at == 5
    assert gap.is_filled is True
    assert gap.to_dict()["filled_at"] == 5


def test_bullish_fvg_partial_fill_keeps_filled_at_none():
    highs = [10.0, 11.5, 12.0, 11.8]
    lows = [9.0, 9.8, 11.0, 10.6]
    gaps = detect_fvg(_frame(highs, lows), min_size_pct=0.05)
    gap = [g for g in gaps if g.direction == "bullish"][0]
    assert gap.filled_pct == pytest.approx(0.4)
    assert gap.filled_at is None
    assert gap.is_filled is False


def test_bearish_fvg_detected_and_filled():
    highs = [11.5, 11.4, 10.2, 10.6, 11.2]
    lows = [11.0, 10.4, 9.8, 9.9, 9.5]
    # Gap at i=2: high[2]=10.2 < low[0]=11.0; zone [10.2, 11.0].
    # i=3 high 10.6 -> 50% fill; i=4 high 11.2 -> full fill at bar 4.
    gaps = detect_fvg(_frame(highs, lows), min_size_pct=0.05)
    bear = [g for g in gaps if g.direction == "bearish"]
    assert len(bear) == 1
    gap = bear[0]
    assert gap.index == 2
    assert gap.top == pytest.approx(11.0) and gap.bottom == pytest.approx(10.2)
    assert gap.filled_pct == pytest.approx(1.0)
    assert gap.filled_at == 4


def test_min_size_filter():
    highs = [10.0, 12.0, 12.0, 12.2]
    lows = [9.0, 9.8, 11.0, 11.8]
    assert len(detect_fvg(_frame(highs, lows), min_size_pct=0.05)) == 1
    assert len(detect_fvg(_frame(highs, lows), min_size_pct=10.0)) == 1  # size is exactly 10%
    assert detect_fvg(_frame(highs, lows), min_size_pct=25.0) == []


def test_fvg_factor_series_respects_fill_and_age():
    highs = [10.0, 11.5, 12.0, 11.8, 11.2, 11.5]
    lows = [9.0, 9.8, 11.0, 11.2, 10.7, 9.8]
    gaps = detect_fvg(_frame(highs, lows), min_size_pct=0.05)
    factor = fvg_factor_series(gaps, 6, max_age=100)
    # Known at close of bar 2 (value applies to bar 2), filled at bar 5.
    assert list(factor) == [0.0, 0.0, 1.0, 1.0, 1.0, 0.0]
    # Expiry: gap index 2 with max_age 2 is active on bars 2,3,4 only.
    aged = fvg_factor_series(gaps, 5, max_age=2)
    assert list(aged) == [0.0, 0.0, 1.0, 1.0, 1.0]
    # Active as of the final bar (6 bars, filled at 5) -> none.
    assert active_fvgs(gaps, 6, max_age=100) == []
    # As of bar index 4 (n=5 rows) it is still open.
    assert [g.index for g in active_fvgs(gaps, 5, max_age=100)] == [2]


def test_empty_and_short_frames():
    df = _frame([1.0, 2.0], [0.5, 1.0])
    assert detect_fvg(df) == []
    assert list(fvg_factor_series([], 10)) == [0.0] * 10
    assert active_fvgs([], 10) == []


def test_synthetic_fvg_invariants(demo_df):
    cfg = Config(verbose=False, use_rust=False)
    df = demo_df.iloc[:800]
    gaps = detect_fvg(df, config=cfg)
    assert len(gaps) > 5
    for g in gaps:
        assert g.top > g.bottom
        assert g.direction in {"bullish", "bearish"}
        assert 0.0 <= g.filled_pct <= 1.0
        if g.filled_at is not None:
            assert g.filled_at > g.index
            assert g.filled_pct == pytest.approx(1.0)
        if g.direction == "bullish":
            assert g.bottom == pytest.approx(float(df["high"].iloc[g.index - 2]))
            assert g.top == pytest.approx(float(df["low"].iloc[g.index]))
        else:
            assert g.bottom == pytest.approx(float(df["high"].iloc[g.index]))
            assert g.top == pytest.approx(float(df["low"].iloc[g.index - 2]))
    factor = fvg_factor_series(gaps, len(df), max_age=cfg.fvg_max_age)
    assert set(np.unique(factor)) <= {-1.0, 0.0, 1.0}
