"""Tests for dealing-range and premium/discount classification."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from htf_suite.premium_discount import classify_zone, dealing_range_features, latest_dealing_range


def _frame(closes, highs=None, lows=None):
    n = len(closes)
    closes = np.asarray(closes, dtype=float)
    highs = np.asarray(highs, dtype=float) if highs is not None else np.full(n, 10.0)
    lows = np.asarray(lows, dtype=float) if lows is not None else np.full(n, 0.0)
    return pd.DataFrame(
        {
            "timestamp": pd.date_range("2024-01-01", periods=n, freq="15min", tz="UTC"),
            "open": closes, "high": highs, "low": lows, "close": closes, "volume": np.ones(n),
        }
    )


def test_zones_and_factors():
    df = _frame([8.0, 2.0, 5.0, 7.0, 1.5, 4.5])
    out = dealing_range_features(df, lookback=100)
    assert list(out.columns) == ["dealing_high", "dealing_low", "dealing_eq", "position_pct", "zone", "range_factor"]
    assert out["dealing_high"].eq(10.0).all() and out["dealing_low"].eq(0.0).all()
    assert out["dealing_eq"].eq(5.0).all()
    assert out["position_pct"].tolist() == pytest.approx([0.8, 0.2, 0.5, 0.7, 0.15, 0.45])
    assert out["zone"].tolist() == ["premium", "discount", "equilibrium", "premium", "discount", "equilibrium"]
    assert out["range_factor"].tolist() == [-1.0, 1.0, 0.0, -1.0, 1.0, 0.0]


def test_rolling_lookback_is_causal():
    n = 10
    highs = np.arange(1, n + 1, dtype=float) + 10  # 11..20
    lows = np.arange(1, n + 1, dtype=float)        # 1..10
    closes = (highs + lows) / 2.0                  # 6..15
    df = _frame(closes, highs, lows)
    out = dealing_range_features(df, lookback=3)
    # At bar 5 the rolling window is bars 3..5 -> highs 14..16, lows 4..6, close 11.
    assert out["dealing_high"].iloc[5] == 16.0
    assert out["dealing_low"].iloc[5] == 4.0
    assert out["position_pct"].iloc[5] == pytest.approx((11.0 - 4.0) / (16.0 - 4.0))
    # Future bars never change an earlier row.
    shorter = dealing_range_features(df.iloc[:6], lookback=3)
    pd.testing.assert_frame_equal(out.iloc[:6], shorter)


def test_latest_dealing_range_matches_last_row():
    df = _frame([8.0, 2.0, 5.0, 7.0])
    dr = latest_dealing_range(df, lookback=100)
    assert dr.high == 10.0 and dr.low == 0.0 and dr.equilibrium == 5.0
    assert dr.position_pct == pytest.approx(0.7)
    assert dr.zone == "premium"
    assert dr.to_dict() == {
        "high": 10.0, "low": 0.0, "equilibrium": 5.0, "position_pct": pytest.approx(0.7), "zone": "premium"
    }


def test_flat_range_is_equilibrium():
    df = _frame([5.0, 5.0, 5.0], highs=[5.0] * 3, lows=[5.0] * 3)
    out = dealing_range_features(df, lookback=3)
    assert out["position_pct"].eq(0.5).all()
    assert out["zone"].eq("equilibrium").all()
    assert out["range_factor"].eq(0.0).all()


def test_classify_zone_boundaries():
    assert classify_zone(0.61) == "premium"
    assert classify_zone(0.6) == "equilibrium"
    assert classify_zone(0.41) == "equilibrium"
    assert classify_zone(0.4) == "equilibrium"
    assert classify_zone(0.39) == "discount"


def test_invalid_inputs():
    df = _frame([5.0, 5.0])
    with pytest.raises(ValueError):
        dealing_range_features(df, lookback=0)
    with pytest.raises(ValueError):
        latest_dealing_range(df.iloc[:0], lookback=3)
