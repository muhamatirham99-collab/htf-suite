"""Market data loading, validation, repair, and reproducible synthetic data."""

from __future__ import annotations

import logging
import os
from pathlib import Path
from typing import Optional

import numpy as np
import pandas as pd

from .config import parse_timeframe
from .utils import OHLCV_COLUMNS, clean_ohlcv_frame

logger = logging.getLogger("htf_suite.data")

REQUIRED_COLUMNS = ["timestamp", "open", "high", "low", "close", "volume"]


class DataValidationError(ValueError):
    """Raised when input OHLCV data is structurally invalid."""


class DataLoader:
    """Load and validate OHLCV candles.

    Every loader returns a canonical frame with columns
    ``timestamp, open, high, low, close, volume``, UTC-aware timestamps,
    sorted ascending and a clean ``RangeIndex``.
    """

    # ------------------------------------------------------------------ validation
    @staticmethod
    def validate(
        df: pd.DataFrame,
        auto_fix: bool = True,
        min_rows: int = 1,
        logger_: Optional[logging.Logger] = None,
    ) -> pd.DataFrame:
        log = logger_ or logger
        if not isinstance(df, pd.DataFrame):
            raise DataValidationError("data must be a pandas DataFrame")
        if df.empty:
            raise DataValidationError("data is empty")

        work = df.copy()
        work.columns = [str(c).strip().lower() for c in work.columns]
        missing_cols = [c for c in REQUIRED_COLUMNS if c not in work.columns]
        if missing_cols:
            raise DataValidationError(
                "missing required column(s): " + ", ".join(missing_cols)
                + "; expected timestamp, open, high, low, close, volume"
            )
        work = work[REQUIRED_COLUMNS].copy()

        # Timestamps: parse and normalize to UTC. Invalid timestamps are dropped
        # (auto_fix) or rejected (strict).
        work["timestamp"] = pd.to_datetime(work["timestamp"], utc=True, errors="coerce")
        for col in ("open", "high", "low", "close", "volume"):
            work[col] = pd.to_numeric(work[col], errors="coerce")
        work = work.replace([np.inf, -np.inf], np.nan)

        n_input = len(work)
        bad_ts = work["timestamp"].isna()
        if bad_ts.any():
            if not auto_fix:
                raise DataValidationError(f"{int(bad_ts.sum())} row(s) have invalid timestamps")
            log.warning("Dropping %d row(s) with invalid timestamps", int(bad_ts.sum()))
            work = work.loc[~bad_ts]

        price_cols = ["open", "high", "low", "close"]
        nonpositive = (work[price_cols] <= 0).any(axis=1)
        missing_ohlc = work[price_cols].isna().any(axis=1)
        volume_bad = work["volume"].isna() | (work["volume"] < 0)
        # A high below the low is structurally impossible; repair or reject.
        inverted = work["high"] < work["low"]
        inverted = inverted.fillna(False)

        issues = nonpositive | missing_ohlc | (work["high"].isna()) | (work["low"].isna())
        if not auto_fix:
            if issues.any():
                raise DataValidationError(
                    f"{int(issues.sum())} row(s) have missing or non-positive OHLC prices"
                )
            if volume_bad.any():
                raise DataValidationError(f"{int(volume_bad.sum())} row(s) have invalid volume")
            if inverted.any():
                raise DataValidationError(f"{int(inverted.sum())} row(s) have high < low")
        else:
            if issues.any():
                log.warning("Dropping %d malformed OHLC row(s)", int(issues.sum()))
                work = work.loc[~issues]
            if volume_bad.any():
                log.warning("Fixing %d missing/negative volume value(s) to 0", int(volume_bad.sum()))
                work["volume"] = work["volume"].mask(volume_bad, 0.0)
            if inverted.any():
                log.warning("Repairing %d row(s) where high < low", int(inverted.sum()))

        if work.empty:
            raise DataValidationError("no valid rows remain after validation")

        # Enforce OHLC consistency: wicks must at least cover open/close.
        open_, high, low, close = work["open"], work["high"], work["low"], work["close"]
        new_high = pd.concat([high, open_, close], axis=1).max(axis=1)
        new_low = pd.concat([low, open_, close], axis=1).min(axis=1)
        repaired = (new_high != high) | (new_low != low)
        if repaired.any():
            if not auto_fix:
                raise DataValidationError(f"{int(repaired.sum())} row(s) have OHLC inconsistent wicks")
            log.warning("Repairing %d row(s) with high/low inconsistent with open/close", int(repaired.sum()))
            work["high"] = new_high
            work["low"] = new_low

        before_dedup = len(work)
        work = work.sort_values("timestamp", kind="mergesort")
        work = work.drop_duplicates(subset="timestamp", keep="last").reset_index(drop=True)
        if len(work) < before_dedup:
            log.warning("Removed %d duplicate timestamp row(s)", before_dedup - len(work))

        if len(work) < min_rows:
            raise DataValidationError(f"need at least {min_rows} valid row(s), got {len(work)}")
        if auto_fix and n_input != len(work):
            log.info("Data validation kept %d of %d input rows", len(work), n_input)

        return clean_ohlcv_frame(work)

    # ------------------------------------------------------------------ file IO
    @classmethod
    def load_csv(
        cls,
        path: str | os.PathLike[str],
        auto_fix: bool = True,
        **read_csv_kwargs,
    ) -> pd.DataFrame:
        p = Path(path)
        if not p.exists():
            raise FileNotFoundError(f"CSV file not found: {p}")
        df = pd.read_csv(p, **read_csv_kwargs)
        return cls.validate(df, auto_fix=auto_fix)

    @classmethod
    def load_parquet(cls, path: str | os.PathLike[str], auto_fix: bool = True) -> pd.DataFrame:
        p = Path(path)
        if not p.exists():
            raise FileNotFoundError(f"Parquet file not found: {p}")
        try:
            df = pd.read_parquet(p)
        except ImportError as exc:  # pragma: no cover - depends on optional engine
            raise DataValidationError("Parquet support requires pyarrow or fastparquet") from exc
        if "timestamp" not in df.columns and isinstance(df.index, pd.DatetimeIndex):
            df = df.reset_index()
        return cls.validate(df, auto_fix=auto_fix)

    @classmethod
    def load(cls, path: str | os.PathLike[str], auto_fix: bool = True) -> pd.DataFrame:
        suffix = Path(path).suffix.lower()
        if suffix in {".parquet", ".pq"}:
            return cls.load_parquet(path, auto_fix=auto_fix)
        if suffix in {".csv", ".txt", ".tsv"}:
            sep = "\t" if suffix == ".tsv" else ","
            return cls.load_csv(path, auto_fix=auto_fix, sep=sep)
        raise DataValidationError(f"unsupported data file extension: {suffix or '<none>'}")

    @staticmethod
    def save_csv(df: pd.DataFrame, path: str | os.PathLike[str]) -> Path:
        p = Path(path)
        p.parent.mkdir(parents=True, exist_ok=True)
        df.to_csv(p, index=False)
        return p

    @staticmethod
    def save_parquet(df: pd.DataFrame, path: str | os.PathLike[str]) -> Path:
        p = Path(path)
        p.parent.mkdir(parents=True, exist_ok=True)
        df.to_parquet(p, index=False)
        return p

    # ------------------------------------------------------------------ synthetic
    @classmethod
    def synthetic(
        cls,
        n: int = 4000,
        freq: str = "15min",
        seed: int = 42,
        start: str = "2024-01-01",
        start_price: float = 100.0,
        symbol: str = "SYNTH",
    ) -> pd.DataFrame:
        """Generate deterministic, regime-switching OHLCV data.

        The generator blends trend regimes, volatility clustering and volume
        spikes so every confluence component has realistic structure to find.
        The same seed always produces the same candles.
        """

        if n < 10:
            raise ValueError("n must be at least 10")
        if start_price <= 0:
            raise ValueError("start_price must be positive")
        rule, _ = parse_timeframe(freq)
        rng = np.random.default_rng(int(seed))

        # --- trend regimes: piecewise constant drift, switching with random duration
        drift = np.zeros(n, dtype=float)
        i = 0
        while i < n:
            length = int(rng.integers(70, 240))
            regime = int(rng.choice([-1, 0, 1], p=[0.34, 0.12, 0.54]))
            strength = rng.uniform(0.00028, 0.00085)
            # drift scales inversely with bar length so higher timeframes trend similarly
            drift[i : min(n, i + length)] = regime * strength * (15.0 / max(1.0, _bar_minutes(rule)))
            i += length

        # --- volatility clustering (GARCH-like) plus occasional shock days
        base_vol = 0.0016 * np.sqrt(15.0 / max(1.0, _bar_minutes(rule)))
        base_vol = float(np.clip(base_vol, 0.00025, 0.03))
        vol = np.empty(n, dtype=float)
        vol[0] = base_vol
        shock = np.zeros(n, dtype=float)
        shock_mask = rng.random(n) < 0.004
        shock[shock_mask] = rng.uniform(2.5, 5.0, size=int(shock_mask.sum())) * base_vol
        for t in range(1, n):
            vol[t] = np.sqrt(
                0.08 * base_vol**2 + 0.86 * vol[t - 1] ** 2 + 0.06 * (base_vol * rng.standard_normal()) ** 2
            ) + shock[t]

        # --- returns with mild mean reversion against stretched moves
        noise = rng.standard_normal(n)
        log_ret = np.empty(n, dtype=float)
        running = 0.0
        for t in range(n):
            reversion = -0.012 * running
            r = drift[t] + reversion + vol[t] * noise[t]
            log_ret[t] = float(np.clip(r, -0.08, 0.08))
            running = 0.97 * running + log_ret[t]

        close = np.empty(n, dtype=float)
        open_ = np.empty(n, dtype=float)
        high = np.empty(n, dtype=float)
        low = np.empty(n, dtype=float)
        prev = start_price
        for t in range(n):
            o = prev * (1.0 + rng.normal(0.0, min(0.0004, base_vol * 0.2)))
            o = max(o, 0.01)
            c = max(o * float(np.exp(log_ret[t])), 0.01)
            wick_scale = vol[t] * rng.uniform(0.35, 1.1)
            h = max(o, c) * (1.0 + abs(rng.normal(0.0, wick_scale)))
            l = min(o, c) * (1.0 - abs(rng.normal(0.0, wick_scale)))
            l = max(l, 0.01)
            open_[t], close[t], high[t], low[t] = o, c, h, l
            prev = c

        volume_base = rng.uniform(1500.0, 4200.0) * (15.0 / max(1.0, _bar_minutes(rule))) ** 0.35
        volume = volume_base * np.exp(rng.normal(0.0, 0.35, size=n))
        volume *= 1.0 + 2.2 * np.abs(log_ret) / np.maximum(vol, 1e-12) * 0.45
        volume = np.maximum(volume, 1.0).round(4)

        timestamps = pd.date_range(start=start, periods=n, freq=rule, tz="UTC")
        out = pd.DataFrame(
            {
                "timestamp": timestamps,
                "open": np.round(open_, 6),
                "high": np.round(high, 6),
                "low": np.round(low, 6),
                "close": np.round(close, 6),
                "volume": volume,
            }
        )
        # rounds can create micro-inconsistencies at the 6th decimal
        out["high"] = out[["high", "open", "close"]].max(axis=1)
        out["low"] = out[["low", "open", "close"]].min(axis=1)
        validated = cls.validate(out, auto_fix=True)
        validated.attrs["symbol"] = symbol
        validated.attrs["seed"] = int(seed)
        return validated


def _bar_minutes(rule: str) -> float:
    low = rule.lower()
    if low.endswith("min"):
        return float(low[:-3])
    if low.endswith("h"):
        return float(low[:-1]) * 60.0
    if low.endswith("d"):
        return float(low[:-1]) * 1440.0
    if low.endswith("w"):
        return float(low[:-1]) * 10080.0
    if low == "ms":
        return 43200.0
    return 15.0
