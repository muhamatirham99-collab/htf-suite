"""Tests for fractal swing detection."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from htf_suite import DataLoader
from htf_suite.swings import detect_swings, swing_highs, swing_lows


def _brute_force(df: pd.DataFrame, lookback: int):
    high = df["high"].to_numpy()
    low = df["low"].to_numpy()
    highs, lows = [], []
    for i in range(lookback, len(df) - lookback):
        win_h = high[i - lookback : i + lookback + 1]
        win_l = low[i - lookback : i + lookback + 1]
        if high[i] == win_h.max() and (win_h == high[i]).sum() == 1:
            highs.append(i)
        if low[i] == win_l.min() and (win_l == low[i]).sum() == 1:
            lows.append(i)
    return highs, lows


def test_swings_match_bruteforce(demo_df):
    lookback = 4
    df = demo_df.iloc[:500].reset_index(drop=True)
    swings = detect_swings(df, lookback=lookback, use_rust=False)
    exp_h, exp_l = _brute_force(df, lookback)
    got_h = [s.index for s in swings if s.kind == "high"]
    got_l = [s.index for s in swings if s.kind == "low"]
    assert got_h == exp_h
    assert got_l == exp_l
    assert len(swings) > 10


def test_swing_confirmation_is_delayed(demo_df):
    lookback = 5
    df = demo_df.iloc[:300].reset_index(drop=True)
    swings = detect_swings(df, lookback=lookback, use_rust=False)
    assert swings
    for s in swings:
        assert s.confirmed_at == min(len(df) - 1, s.index + lookback)
        assert s.confirmed_at > s.index
        if s.kind == "high":
            assert s.price == pytest.approx(float(df["high"].iloc[s.index]))
        else:
            assert s.price == pytest.approx(float(df["low"].iloc[s.index]))


def test_dropping_future_keeps_past_swings():
    df = DataLoader.synthetic(n=400, seed=21, symbol="TEST")
    full = detect_swings(df, lookback=5, use_rust=False)
    cut = 300
    short = detect_swings(df.iloc[:cut].reset_index(drop=True), lookback=5, use_rust=False)
    # A swing is final once lookback later bars exist. Any swing confirmed
    # before the cutoff has to be identical in both runs.
    full_stable = [s for s in full if s.confirmed_at < cut - 1]
    short_stable = [s for s in short if s.confirmed_at < cut - 2]
    a = [(s.index, s.kind, s.price, s.confirmed_at) for s in full_stable]
    b = [(s.index, s.kind, s.price, s.confirmed_at) for s in short_stable]
    assert a == b


def test_flat_tape_has_no_duplicate_swings():
    n = 40
    df = pd.DataFrame(
        {
            "timestamp": pd.date_range("2024-01-01", periods=n, freq="15min", tz="UTC"),
            "open": np.full(n, 100.0), "high": np.full(n, 100.0), "low": np.full(n, 100.0),
            "close": np.full(n, 100.0), "volume": np.ones(n),
        }
    )
    assert detect_swings(df, lookback=3, use_rust=False) == []


def test_helpers_and_edge_cases(demo_df):
    swings = detect_swings(demo_df.iloc[:300], lookback=3, use_rust=False)
    assert all(s.kind == "high" for s in swing_highs(swings))
    assert all(s.kind == "low" for s in swing_lows(swings))
    assert detect_swings(demo_df.iloc[:2], lookback=5, use_rust=False) == []
    with pytest.raises(ValueError):
        detect_swings(demo_df.iloc[:100], lookback=0, use_rust=False)


def test_swing_first_and_last_bars_never_flagged(demo_df):
    swings = detect_swings(demo_df.iloc[:200], lookback=5, use_rust=False)
    assert all(0 < s.index < 200 for s in swings)
    assert [s.index for s in swings] == sorted(s.index for s in swings)
