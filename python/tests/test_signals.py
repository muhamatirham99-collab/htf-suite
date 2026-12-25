"""Tests for signal generation and cooldown handling."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from htf_suite import Config, FACTOR_NAMES
from htf_suite.config import FACTOR_COLUMNS
from htf_suite.signals import (
    SignalGenerator,
    generate_signals,
    score_features,
    signals_to_frame,
)


def _scored(scores, **extra):
    n = len(scores)
    df = pd.DataFrame(
        {
            "timestamp": pd.date_range("2024-01-01", periods=n, freq="15min", tz="UTC"),
            "open": 100.0, "high": 100.5, "low": 99.5, "close": 100.0, "volume": 10.0,
            "score": scores,
        }
    )
    for key, value in extra.items():
        df[key] = value
    return df


def test_cooldown_applies_across_directions():
    cfg = Config(verbose=False, confluence_threshold=0.5, cooldown_bars=2)
    scores = [0.6, 0.7, 0.8, -0.6, -0.7, 0.0, 0.9, 0.95, 0.1]
    signals, out = SignalGenerator(cfg).generate(_scored(scores))
    assert [s.index for s in signals] == [0, 3, 6]
    assert [s.direction for s in signals] == ["long", "short", "long"]
    assert out["long_signal"].tolist() == [True, False, False, False, False, False, True, False, False]
    assert out["short_signal"].tolist() == [False, False, False, True, False, False, False, False, False]
    assert out["signal"].tolist() == ["long", "", "", "short", "", "", "long", "", ""]


def test_zero_cooldown_allows_adjacent_signals():
    cfg = Config(verbose=False, confluence_threshold=0.5, cooldown_bars=0)
    signals, _ = SignalGenerator(cfg).generate(_scored([0.6, -0.6, 0.7, 0.1]))
    assert [s.index for s in signals] == [0, 1, 2]


def test_threshold_is_inclusive():
    cfg = Config(verbose=False, confluence_threshold=0.55, cooldown_bars=0)
    scores = [0.55, -0.55, 0.549, -0.549]
    signals, _ = SignalGenerator(cfg).generate(_scored(scores))
    assert [(s.index, s.direction) for s in signals] == [(0, "long"), (1, "short")]


def test_htf_ready_gates_signals():
    cfg = Config(verbose=False, confluence_threshold=0.5, cooldown_bars=0)
    scores = [0.9] * 6
    htf_close = [np.nan, np.nan, 100.0, 100.0, 100.0, 100.0]
    df = _scored(scores, htf_close=htf_close, htf_ema20=htf_close)
    # Without explicit mask, the generator infers readiness from htf_close/htf_ema20.
    signals, out = SignalGenerator(cfg).generate(df)
    assert [s.index for s in signals] == [2, 3, 4, 5]
    assert not out["long_signal"].iloc[:2].any()
    # Explicit mask overrides.
    ready = pd.Series([True, True, False, True, False, True])
    signals2, out2 = SignalGenerator(cfg).generate(df, htf_ready=ready)
    assert [s.index for s in signals2] == [0, 1, 3, 5]
    assert out2["long_signal"].tolist() == [True, True, False, True, False, True]


def test_factors_are_attached_to_signals():
    cfg = Config(verbose=False, confluence_threshold=0.5, cooldown_bars=0)
    scores = [0.9, 0.1]
    df = _scored(scores)
    for name in FACTOR_NAMES:
        df[FACTOR_COLUMNS[name]] = 0.0
    df.loc[0, "htf_trend"] = 1.0
    df.loc[0, "fvg"] = 1.0
    df.loc[1, "volume_factor"] = -1.0
    signals, _ = SignalGenerator(cfg).generate(df)
    assert len(signals) == 1
    sig = signals[0]
    assert sig.factors["htf_trend"] == 1.0 and sig.factors["fvg"] == 1.0
    assert set(sig.factors) == set(FACTOR_NAMES)
    d = sig.to_dict()
    assert d["bar_index"] == 0 and d["direction"] == "long" and d["score"] == pytest.approx(0.9)


def test_missing_score_column_raises():
    df = _scored([0.9])
    with pytest.raises(ValueError, match="score"):
        SignalGenerator(Config(verbose=False)).generate(df.drop(columns=["score"]))


def test_generate_signals_wrapper_and_frame():
    cfg = Config(verbose=False, confluence_threshold=0.5, cooldown_bars=0)
    signals, out = generate_signals(_scored([0.6, -0.6]), cfg)
    assert len(signals) == 2 and "signal" in out.columns
    frame = signals_to_frame(signals)
    assert list(frame.columns[:4]) == ["bar_index", "timestamp", "direction", "score"]
    assert frame["bar_index"].tolist() == [0, 1]


def test_score_features_wrapper_keeps_volume_column():
    n = 25
    close = np.linspace(100.0, 103.0, n)
    feats = pd.DataFrame(
        {
            "timestamp": pd.date_range("2024-01-01", periods=n, freq="15min", tz="UTC"),
            "open": close - 0.1, "high": close + 0.2, "low": close - 0.3, "close": close,
            "volume": np.full(n, 20.0), "atr": np.full(n, 1.0),
            "structure_trend": np.full(n, 1.0),
        }
    )
    out = score_features(feats, Config(verbose=False))
    assert "score" in out.columns and "volume_factor" in out.columns
    assert out["score"].between(-1.0, 1.0).all()
    assert out["volume"].equals(feats["volume"])


def test_pipeline_signal_frame_consistency(pipeline_result):
    out = pipeline_result["df_signals"]
    signals = pipeline_result["signals"]
    assert out["long_signal"].dtype == bool and out["short_signal"].dtype == bool
    assert int(out["long_signal"].sum()) == sum(s.direction == "long" for s in signals)
    assert int(out["short_signal"].sum()) == sum(s.direction == "short" for s in signals)
    assert [s.index for s in signals] == [i for i, label in enumerate(out["signal"]) if label]
    assert not (out["long_signal"] & out["short_signal"]).any()
    cfg = pipeline_result["config"]
    # No signal before the first completed HTF candle.
    first_ready = int(out["htf_close"].notna().idxmax())
    assert not out["signal"].iloc[:first_ready].astype(bool).any()
    # Cooldown respected everywhere.
    idx = [s.index for s in signals]
    for a, b in zip(idx, idx[1:]):
        assert b - a > int(cfg["cooldown_bars"])
    # Threshold respected everywhere.
    for s in signals:
        assert abs(s.score) >= cfg["confluence_threshold"] - 1e-12
