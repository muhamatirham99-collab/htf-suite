"""Tests for the nine-factor weighted confluence scorer."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from htf_suite import Config, DEFAULT_FACTOR_WEIGHTS, FACTOR_NAMES, ConfluenceScorer
from htf_suite.config import FACTOR_COLUMNS, factor_column


def _features(n=40, **cols):
    base = {
        "timestamp": pd.date_range("2024-01-01", periods=n, freq="15min", tz="UTC"),
        "open": np.full(n, 100.0), "high": np.full(n, 100.5), "low": np.full(n, 99.5),
        "close": np.full(n, 100.0), "volume": np.full(n, 50.0), "atr": np.full(n, 1.0),
    }
    base.update(cols)
    return pd.DataFrame(base)


def test_factor_metadata_is_consistent():
    assert len(FACTOR_NAMES) == 9
    assert set(FACTOR_NAMES) == set(DEFAULT_FACTOR_WEIGHTS)
    assert factor_column("volume") == "volume_factor"
    assert all(factor_column(name) != "volume" for name in FACTOR_NAMES)
    with pytest.raises(KeyError):
        factor_column("nope")


def test_flat_market_scores_zero():
    scorer = ConfluenceScorer(Config(verbose=False))
    out = scorer.score(_features())
    assert list(out.columns) == list(FACTOR_NAMES) + ["score"]
    assert (out[list(FACTOR_NAMES)] == 0.0).all().all()
    assert (out["score"] == 0.0).all()


def test_weighted_score_normalisation():
    scorer = ConfluenceScorer(Config(verbose=False))
    total = sum(DEFAULT_FACTOR_WEIGHTS.values())
    assert scorer.weighted_score({name: 1.0 for name in FACTOR_NAMES}) == pytest.approx(1.0)
    assert scorer.weighted_score({name: -1.0 for name in FACTOR_NAMES}) == pytest.approx(-1.0)
    only_htf = {"htf_trend": 1.0}
    assert scorer.weighted_score(only_htf) == pytest.approx(DEFAULT_FACTOR_WEIGHTS["htf_trend"] / total)
    # Clipping guarantees the output stays in [-1, 1].
    assert scorer.weighted_score({name: 5.0 for name in FACTOR_NAMES}) == pytest.approx(1.0)
    assert scorer.weighted_score({name: -5.0 for name in FACTOR_NAMES}) == pytest.approx(-1.0)


def test_custom_weights_and_validation():
    weights = {name: 0.0 for name in FACTOR_NAMES}
    weights["structure"] = 2.5
    weights["volume"] = 0.5
    scorer = ConfluenceScorer(weights=weights)
    score, clean = scorer.score_row({"structure": 1.0, "volume": -1.0, "fvg": 1.0})
    assert score == pytest.approx((2.5 - 0.5) / 3.0)
    assert clean["fvg"] == 1.0  # raw clean map keeps clipped inputs
    with pytest.raises(ValueError, match="unknown"):
        ConfluenceScorer(weights={"made_up": 1.0})
    bad = {name: 1.0 for name in FACTOR_NAMES}
    bad["fvg"] = -1.0
    with pytest.raises(ValueError, match="non-negative"):
        ConfluenceScorer(weights=bad)
    with pytest.raises(ValueError, match="positive"):
        ConfluenceScorer(weights={name: 0.0 for name in FACTOR_NAMES})


def test_individual_factor_computation():
    n = 30
    close = np.linspace(100.0, 110.0, n)  # steady uptrend, 10-bar ROC > 0.25 ATR%
    open_ = close - 0.4                  # bullish candles
    feats = _features(
        n=n,
        open=open_,
        close=close,
        high=close + 0.2,
        low=open_ - 0.2,
        htf_ema20=[np.nan] * 5 + [100.0] * (n - 5),
        htf_close=[np.nan] * 5 + [101.0] * (n - 5),
        htf_open=[np.nan] * 5 + [100.0] * (n - 5),
        range_factor=np.full(n, -1.0),
        sweep_factor=np.full(n, 1.0),
        fvg_factor=np.full(n, -1.0),
        ob_factor=np.full(n, 1.0),
        structure_trend=np.full(n, 1.0),
        volume=np.full(n, 100.0),
    )
    # Volume spikes on bars 12 (bullish) and 13 (bearish) -> +1 then -1.
    feats.loc[12, "volume"] = 5000.0
    feats.loc[13, "volume"] = 5000.0
    feats.loc[13, "close"] = feats.loc[13, "open"] - 0.1

    factors = ConfluenceScorer.compute_factors(feats)
    assert list(factors.columns) == list(FACTOR_NAMES)
    assert factors.loc[0, "htf_trend"] == 0.0  # no HTF data yet
    assert factors.loc[10, "htf_trend"] == 1.0  # close 103 > EMA20 100
    assert factors.loc[10, "htf_candle"] == 1.0
    assert factors.loc[10, "range_position"] == -1.0
    assert factors.loc[10, "liquidity_sweep"] == 1.0
    assert factors.loc[10, "fvg"] == -1.0
    assert factors.loc[10, "order_block"] == 1.0
    assert factors.loc[10, "structure"] == 1.0
    assert factors.loc[10, "momentum"] == 1.0
    assert factors.loc[12, "volume"] == 1.0
    assert factors.loc[13, "volume"] == -1.0
    assert factors.loc[0, "volume"] == 0.0
    # Values are strictly -1 / 0 / +1.
    assert set(np.unique(factors.to_numpy())) <= {-1.0, 0.0, 1.0}


def test_htf_trend_switches_with_close_and_htf_candle_flat():
    n = 4
    feats = _features(
        n=n,
        close=[99.0, 101.0, 101.0, 99.0],
        open=[99.0, 100.0, 100.0, 100.0],
        htf_ema20=[100.0] * n,
        htf_close=[100.0, 100.0, 100.0, 100.0],
        htf_open=[100.0, 101.0, 100.0, 102.0],
    )
    factors = ConfluenceScorer.compute_factors(feats)
    assert factors["htf_trend"].tolist() == [-1.0, 1.0, 1.0, -1.0]
    assert factors["htf_candle"].tolist() == [0.0, -1.0, 0.0, -1.0]


def test_volume_spike_requires_conviction_and_direction():
    n = 30
    base = _features(n=n, close=np.full(n, 100.0), open=np.full(n, 100.0))
    base.loc[25, "volume"] = 1000.0
    base.loc[25, "close"] = 100.0
    base.loc[25, "open"] = 100.0
    factors = ConfluenceScorer.compute_factors(base)
    assert factors["volume"].sum() == 0.0  # doji spike gives no direction
    base.loc[25, "close"] = 100.5  # now bullish
    factors = ConfluenceScorer.compute_factors(base)
    assert factors.loc[25, "volume"] == 1.0
    assert factors.drop(index=25)["volume"].eq(0.0).all()


def test_momentum_threshold_relative_to_atr():
    n = 15
    close = np.full(n, 100.0)
    close[10:] = 101.0  # +1% over 10 bars
    feats = _features(n=n, close=close, open=close, high=close + 0.5, low=close - 0.5, atr=np.full(n, 1.0))
    factors = ConfluenceScorer.compute_factors(feats)
    # threshold = 0.25 * ATR / close = 0.25% -> +1% clears it.
    assert factors["momentum"].iloc[10] == 1.0
    # With a huge ATR (10% of price -> 2.5% threshold) momentum is neutral.
    feats["atr"] = 10.0
    factors = ConfluenceScorer.compute_factors(feats)
    assert factors["momentum"].iloc[10] == 0.0


def test_score_bounds_on_pipeline_features(pipeline_result):
    df = pipeline_result["df"]
    cfg = pipeline_result["config"]
    scorer = ConfluenceScorer(Config.from_dict(cfg))
    out = scorer.score(df)
    assert out["score"].between(-1.0, 1.0).all()
    expected = scorer.weighted_score(dict(zip(FACTOR_NAMES, out[list(FACTOR_NAMES)].iloc[-1])))
    assert out["score"].iloc[-1] == pytest.approx(expected)
    for name in FACTOR_NAMES:
        assert factor_column(name) in pipeline_result["df"].columns
    # The OHLCV volume column is untouched by scoring.
    assert "volume" in pipeline_result["df_signals"].columns
    assert pipeline_result["df_signals"]["volume"].notna().all()
