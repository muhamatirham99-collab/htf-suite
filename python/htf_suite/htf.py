"""Higher-timeframe engine with strict anti-repaint merging."""

from __future__ import annotations

from typing import Optional

import numpy as np
import pandas as pd

from .config import Config, parse_timeframe
from .utils import atr, ema

OHLCV_AGG = {
    "open": "first",
    "high": "max",
    "low": "min",
    "close": "last",
    "volume": "sum",
}

HTF_COLUMNS = ["open", "high", "low", "close", "volume", "ema20", "ema50", "atr14", "trend_flag"]


def htf_close_delta(rule: str, seconds: float) -> pd.Timedelta | pd.DateOffset:
    """Time between an HTF candle's open timestamp and when it is complete."""

    if rule.upper() == "MS":
        return pd.offsets.MonthBegin(1)
    return pd.Timedelta(seconds=seconds)


def resample_ohlcv(df: pd.DataFrame, rule: str) -> pd.DataFrame:
    """Resample LTF OHLCV into HTF candles labelled by candle open time."""

    if "timestamp" not in df.columns:
        raise ValueError("DataFrame must contain a 'timestamp' column")
    work = df.copy()
    work["timestamp"] = pd.to_datetime(work["timestamp"], utc=True)
    work = work.sort_values("timestamp").set_index("timestamp")
    resampled = work[["open", "high", "low", "close", "volume"]].resample(
        rule, label="left", closed="left"
    ).agg(OHLCV_AGG)
    # Empty buckets have no close; keep only buckets with actual trades.
    resampled = resampled.dropna(subset=["open", "high", "low", "close"], how="any")
    resampled["volume"] = resampled["volume"].fillna(0.0)
    resampled = resampled.reset_index()
    return resampled


def compute_htf(
    df: pd.DataFrame,
    htf: str | Config = "4h",
    *,
    atr_period: int = 14,
) -> pd.DataFrame:
    """Build HTF OHLCV + indicators and stamp each candle's ``available_at``.

    ``available_at`` is the candle's open timestamp plus the HTF interval: the
    exact moment the candle closes and becomes safe to use. ``merge_htf`` only
    joins candles whose ``available_at`` is at or before an LTF bar's timestamp.
    """

    if isinstance(htf, Config):
        rule, seconds = parse_timeframe(htf.htf)
        atr_period = htf.atr_period
    else:
        rule, seconds = parse_timeframe(htf)

    out = resample_ohlcv(df, rule)
    delta = htf_close_delta(rule, seconds)
    out["available_at"] = out["timestamp"] + delta
    out["ema20"] = ema(out["close"], 20)
    out["ema50"] = ema(out["close"], 50)
    out["atr14"] = atr(out, atr_period)
    spread = out["ema20"] - out["ema50"]
    out["trend_flag"] = np.sign(spread).astype(float)
    # A trend flag of NaN is not useful; flat EMAs mean neutral.
    out["trend_flag"] = out["trend_flag"].fillna(0.0)
    return out


def merge_htf(ltf_df: pd.DataFrame, htf_df: pd.DataFrame) -> pd.DataFrame:
    """Causally merge completed HTF candles onto LTF bars (anti-repaint)."""

    left = ltf_df.copy()
    left["timestamp"] = pd.to_datetime(left["timestamp"], utc=True)
    # merge_asof requires global sorting on the join key.
    left = left.sort_values("timestamp", kind="mergesort").reset_index(drop=True)

    right = htf_df.copy()
    rename = {col: f"htf_{col}" for col in HTF_COLUMNS if col in right.columns}
    right = right.rename(columns=rename)
    if "available_at" not in right.columns:
        raise ValueError("htf_df must contain an 'available_at' column; use compute_htf()")
    # Normalize names after prefixing: timestamp -> htf_timestamp, available_at -> htf_available_at
    right = right.rename(columns={"timestamp": "htf_timestamp", "available_at": "htf_available_at"})
    keep = ["htf_available_at", "htf_timestamp"] + [c for c in rename.values() if c not in {"htf_timestamp"}]
    right = right[keep].sort_values("htf_available_at", kind="mergesort").reset_index(drop=True)

    # Duplicate available_at values would break merge_asof's uniqueness assumption.
    right = right.drop_duplicates(subset="htf_available_at", keep="last")

    merged = pd.merge_asof(
        left,
        right,
        left_on="timestamp",
        right_on="htf_available_at",
        direction="backward",
        allow_exact_matches=True,
    )
    return merged


def prepare_htf(df: pd.DataFrame, config: Config) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Return ``(merged_ltf, htf_df)`` for a validated LTF frame."""

    htf_df = compute_htf(df, config)
    merged = merge_htf(df, htf_df)
    merged.attrs.update(getattr(df, "attrs", {}))
    return merged, htf_df


def htf_ready_mask(merged: pd.DataFrame) -> pd.Series:
    """True once at least one completed HTF candle is available with EMA20."""

    required = [c for c in ("htf_close", "htf_ema20") if c in merged.columns]
    if not required:
        return pd.Series(False, index=merged.index)
    mask = merged[required].notna().all(axis=1)
    return mask.astype(bool)


def anti_repaint_check(df: pd.DataFrame, config: Config, cut_bars: int = 50) -> bool:
    """Return True when cached HTF columns are identical after dropping the tail."""

    from .pipeline import run_pipeline  # local import avoids a cycle

    full = run_pipeline(df, config, include_backtest=False)
    short = run_pipeline(df.iloc[:-cut_bars].reset_index(drop=True), config, include_backtest=False)
    cols = ["htf_close", "htf_ema20", "htf_open"]
    a = full["df"].iloc[: len(short["df"])][cols].reset_index(drop=True)
    b = short["df"][cols].reset_index(drop=True)
    return bool(a.equals(b))


__all__ = [
    "compute_htf",
    "merge_htf",
    "prepare_htf",
    "resample_ohlcv",
    "htf_ready_mask",
    "anti_repaint_check",
    "HTF_COLUMNS",
]
