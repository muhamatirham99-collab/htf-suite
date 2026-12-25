"""Tests for OHLCV validation, synthetic data and file IO."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from htf_suite import DataLoader, DataValidationError
from htf_suite.utils import OHLCV_COLUMNS


def test_synthetic_schema_and_invariants():
    df = DataLoader.synthetic(n=600, freq="15min", seed=7)
    assert list(df.columns) == list(OHLCV_COLUMNS)
    assert len(df) == 600
    assert isinstance(df["timestamp"].dtype, pd.DatetimeTZDtype)
    assert str(df["timestamp"].dt.tz) == "UTC"
    assert df["timestamp"].is_monotonic_increasing
    assert df["timestamp"].is_unique
    assert (df["high"] >= df[["open", "close", "low"]].max(axis=1)).all()
    assert (df["low"] <= df[["open", "close", "high"]].min(axis=1)).all()
    assert (df[["open", "high", "low", "close"]] > 0).all().all()
    assert (df["volume"] >= 0).all()
    assert isinstance(df.index, pd.RangeIndex)
    assert df.attrs["symbol"] == "SYNTH"


def test_synthetic_is_deterministic_per_seed():
    a = DataLoader.synthetic(n=300, seed=11)
    b = DataLoader.synthetic(n=300, seed=11)
    c = DataLoader.synthetic(n=300, seed=12)
    pd.testing.assert_frame_equal(a, b)
    assert not a["close"].equals(c["close"])


def test_synthetic_validation_errors():
    with pytest.raises(ValueError):
        DataLoader.synthetic(n=5)
    with pytest.raises(ValueError):
        DataLoader.synthetic(n=100, start_price=0)


def test_validate_repairs_and_sorts():
    df = DataLoader.synthetic(n=50, seed=3)
    bad = df.sample(frac=1.0, random_state=1).reset_index(drop=True)  # shuffled
    bad.loc[3, "volume"] = -10.0
    bad.loc[7, "high"] = bad.loc[7, "low"] - 1.0  # inverted wick
    dup = bad.iloc[[5]].copy()
    bad = pd.concat([bad, dup], ignore_index=True)
    fixed = DataLoader.validate(bad, auto_fix=True)
    assert len(fixed) == 50  # duplicate dropped, nothing lost
    assert fixed["timestamp"].is_monotonic_increasing
    assert fixed["timestamp"].is_unique
    assert (fixed["volume"] >= 0).all()
    assert (fixed["high"] >= fixed["low"]).all()


def test_validate_drops_invalid_rows_when_autofix():
    df = DataLoader.synthetic(n=20, seed=3)
    bad = df.copy()
    bad.loc[2, "close"] = np.nan
    bad.loc[5, "open"] = -1.0
    bad["timestamp"] = bad["timestamp"].astype(object)
    bad.loc[8, "timestamp"] = "not-a-date"
    fixed = DataLoader.validate(bad, auto_fix=True)
    assert len(fixed) == 17
    assert fixed["timestamp"].is_monotonic_increasing


def test_validate_strict_rejects_bad_data():
    df = DataLoader.synthetic(n=10, seed=3)
    bad = df.copy()
    bad["high"] = bad["low"] - 1.0
    with pytest.raises(DataValidationError):
        DataLoader.validate(bad, auto_fix=False)


def test_validate_missing_columns_raises():
    df = pd.DataFrame({"timestamp": ["2024-01-01"], "close": [1.0]})
    with pytest.raises(DataValidationError, match="missing required column"):
        DataLoader.validate(df)


def test_validate_empty_raises():
    with pytest.raises(DataValidationError):
        DataLoader.validate(pd.DataFrame())


def test_case_insensitive_columns_and_order():
    df = DataLoader.synthetic(n=30, seed=1)
    upper = df.rename(columns={c: c.upper() for c in df.columns})
    fixed = DataLoader.validate(upper)
    assert list(fixed.columns) == list(OHLCV_COLUMNS)
    pd.testing.assert_frame_equal(fixed, df.reset_index(drop=True))


def test_save_and_load_csv_roundtrip(tmp_path):
    df = DataLoader.synthetic(n=120, seed=5)
    path = DataLoader.save_csv(df, tmp_path / "BTCUSDT_15m.csv")
    loaded = DataLoader.load_csv(path)
    assert len(loaded) == 120
    assert list(loaded.columns) == list(OHLCV_COLUMNS)
    pd.testing.assert_series_equal(loaded["close"], df["close"], check_exact=False)


def test_load_dispatches_and_rejects_unknown_extension(tmp_path):
    df = DataLoader.synthetic(n=80, seed=6)
    csv_path = DataLoader.save_csv(df, tmp_path / "ETHUSDT_1h.csv")
    assert len(DataLoader.load(csv_path)) == 80
    with pytest.raises(DataValidationError, match="unsupported data file extension"):
        DataLoader.load(tmp_path / "data.xyz")


def test_load_missing_file(tmp_path):
    with pytest.raises(FileNotFoundError):
        DataLoader.load_csv(tmp_path / "nope.csv")


def test_parquet_roundtrip_if_engine_available(tmp_path):
    pytest.importorskip("pyarrow")
    df = DataLoader.synthetic(n=60, seed=9)
    path = DataLoader.save_parquet(df, tmp_path / "data.parquet")
    loaded = DataLoader.load_parquet(path)
    assert len(loaded) == 60
    pd.testing.assert_series_equal(loaded["close"], df["close"], check_exact=False)
