"""Tests for the anti-repaint HTF engine."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from htf_suite import Config
from htf_suite.htf import (
    HTF_COLUMNS,
    anti_repaint_check,
    compute_htf,
    htf_ready_mask,
    merge_htf,
    prepare_htf,
    resample_ohlcv,
)


def test_resample_ohlcv_aggregation(demo_df):
    htf = resample_ohlcv(demo_df, "4h")
    first16 = demo_df.iloc[:16]
    first = htf.iloc[0]
    assert first["timestamp"] == first16["timestamp"].iloc[0]
    assert first["open"] == pytest.approx(first16["open"].iloc[0], abs=1e-9)
    assert first["close"] == pytest.approx(first16["close"].iloc[-1], abs=1e-9)
    assert first["high"] == pytest.approx(first16["high"].max(), abs=1e-9)
    assert first["low"] == pytest.approx(first16["low"].min(), abs=1e-9)
    assert first["volume"] == pytest.approx(first16["volume"].sum(), abs=1e-6)
    assert len(htf) == 1200 // 16


def test_compute_htf_available_at_is_candle_close():
    df = pd.DataFrame(
        {
            "timestamp": pd.to_datetime(
                ["2024-01-01 00:00", "2024-01-01 00:15", "2024-01-01 00:30", "2024-01-01 00:45"],
                utc=True,
            ),
            "open": [10.0, 10.1, 10.2, 10.3],
            "high": [10.4, 10.5, 10.6, 10.7],
            "low": [9.9, 10.0, 10.1, 10.2],
            "close": [10.2, 10.3, 10.4, 10.5],
            "volume": [1.0, 2.0, 3.0, 4.0],
        }
    )
    cfg = Config(ltf="15min", htf="4h", verbose=False)
    htf = compute_htf(df, cfg)
    assert len(htf) == 1
    row = htf.iloc[0]
    assert row["timestamp"] == pd.Timestamp("2024-01-01 00:00", tz="UTC")
    assert row["available_at"] == pd.Timestamp("2024-01-01 04:00", tz="UTC")
    assert row["close"] == pytest.approx(10.5)
    for col in HTF_COLUMNS:
        assert col in htf.columns


def test_merge_htf_never_uses_unfinished_candle():
    # Two completed 1h candles plus a partial one, on 15m bars.
    ts = pd.date_range("2024-01-01 00:00", periods=8, freq="15min", tz="UTC")
    df = pd.DataFrame(
        {
            "timestamp": ts,
            "open": np.linspace(100, 101, 8),
            "high": np.linspace(101, 102, 8),
            "low": np.linspace(99, 100, 8),
            "close": np.linspace(100.5, 101.5, 8),
            "volume": np.ones(8),
        }
    )
    cfg = Config(ltf="15min", htf="1h", atr_period=2, verbose=False)
    merged, htf = prepare_htf(df, cfg)

    # Bars before 01:00 cannot see any completed HTF candle.
    before = merged[merged["timestamp"] < pd.Timestamp("2024-01-01 01:00", tz="UTC")]
    assert before["htf_close"].isna().all()

    # The bar exactly at 01:00 sees the candle that opened at 00:00 and closed at 01:00.
    at_one = merged[merged["timestamp"] == pd.Timestamp("2024-01-01 01:00", tz="UTC")].iloc[0]
    assert at_one["htf_timestamp"] == pd.Timestamp("2024-01-01 00:00", tz="UTC")
    # Close of the 00:00-01:00 candle = close printed at 00:45 (index 3).
    assert at_one["htf_close"] == pytest.approx(100.92857142857143)
    assert at_one["htf_close"] == pytest.approx(float(df["close"].iloc[3]))

    # Causal invariant on every visible row.
    visible = merged[merged["htf_available_at"].notna()]
    assert (visible["htf_available_at"] <= visible["timestamp"]).all()
    assert (visible["htf_available_at"] - visible["htf_timestamp"] == pd.Timedelta(hours=1)).all()
    # The 01:00 candle is still forming at 01:00 and must not be visible yet.
    assert (visible["htf_timestamp"] != pd.Timestamp("2024-01-01 01:00", tz="UTC")).all()


def test_merge_preserves_row_count_and_columns(demo_df, config):
    merged, htf = prepare_htf(demo_df, config)
    assert len(merged) == len(demo_df)
    assert len(htf) == len(demo_df) // 16
    for col in ("htf_open", "htf_high", "htf_low", "htf_close", "htf_volume", "htf_ema20",
                "htf_ema50", "htf_atr14", "htf_trend_flag", "htf_timestamp", "htf_available_at"):
        assert col in merged.columns
    # Every row after the first 4h close is ready; earlier rows are not.
    ready = htf_ready_mask(merged)
    assert not bool(ready.iloc[:15].any())
    assert bool(ready.iloc[16:].all())


def test_merge_requires_available_at():
    df = pd.DataFrame(
        {
            "timestamp": pd.date_range("2024-01-01", periods=3, freq="15min", tz="UTC"),
            "open": [1.0, 1.0, 1.0], "high": [1.0, 1.0, 1.0], "low": [1.0, 1.0, 1.0],
            "close": [1.0, 1.0, 1.0], "volume": [1.0, 1.0, 1.0],
        }
    )
    with pytest.raises(ValueError, match="available_at"):
        merge_htf(df, df.copy())


def test_anti_repaint_check_helper(demo_df, config):
    assert anti_repaint_check(demo_df, config, cut_bars=50) is True
    assert anti_repaint_check(demo_df, config, cut_bars=16) is True


def test_monthly_timeframe_supported():
    df = pd.DataFrame(
        {
            "timestamp": pd.to_datetime(["2024-01-01", "2024-01-20", "2024-02-03"], utc=True),
            "open": [1.0, 2.0, 3.0], "high": [2.0, 3.0, 4.0], "low": [0.5, 1.5, 2.5],
            "close": [1.5, 2.5, 3.5], "volume": [10.0, 20.0, 30.0],
        }
    )
    htf = compute_htf(df, "1MS")
    assert len(htf) == 2
    assert htf.iloc[0]["available_at"] == pd.Timestamp("2024-02-01", tz="UTC")
    cfg = Config(ltf="1D", htf="1MS", verbose=False)
    merged, _ = prepare_htf(df, cfg)
    # No LTF bar prints on Feb 1 itself, so the first bar that can see the
    # January HTF candle is the next available bar, Feb 3.
    first_visible = merged.loc[merged["htf_close"].notna(), "timestamp"].iloc[0]
    assert first_visible == pd.Timestamp("2024-02-03", tz="UTC")
    assert merged.loc[merged["timestamp"] == pd.Timestamp("2024-02-03", tz="UTC"), "htf_close"].iloc[0] == pytest.approx(2.5)

