"""Shared numeric, time-series, and serialization helpers."""

from __future__ import annotations

import math
from dataclasses import asdict, is_dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Any, Iterable, Optional

import numpy as np
import pandas as pd

from .config import align_timestamp_to_timeframe, parse_timeframe

OHLCV_COLUMNS = ["timestamp", "open", "high", "low", "close", "volume"]


def safe_div(numerator: float, denominator: float, default: float = 0.0) -> float:
    """Divide without raising on zero / NaN denominators."""

    try:
        if denominator == 0 or pd.isna(denominator) or pd.isna(numerator):
            return default
        value = numerator / denominator
        return value if math.isfinite(float(value)) else default
    except (TypeError, ZeroDivisionError, ValueError):
        return default


def clamp(value: float, low: float, high: float) -> float:
    return float(max(low, min(high, value)))


def finite_or(value: Any, default: Optional[float] = 0.0) -> Optional[float]:
    """Return a JSON-safe finite float (or ``default`` for NaN / inf)."""

    try:
        f = float(value)
    except (TypeError, ValueError):
        return default
    if not math.isfinite(f):
        return default
    return f


def ema(series: pd.Series, span: int) -> pd.Series:
    """Standard exponential moving average (adjust=False, causal)."""

    return pd.Series(series, dtype="float64").ewm(span=int(span), adjust=False, min_periods=1).mean()


def atr(df: pd.DataFrame, period: int = 14) -> pd.Series:
    """Wilder's Average True Range. Causal: row *i* only uses data up to *i*."""

    high = pd.Series(df["high"], dtype="float64")
    low = pd.Series(df["low"], dtype="float64")
    close = pd.Series(df["close"], dtype="float64")
    prev_close = close.shift(1)
    tr = pd.concat(
        [(high - low).abs(), (high - prev_close).abs(), (low - prev_close).abs()],
        axis=1,
    ).max(axis=1)
    # Wilder smoothing == EMA(alpha = 1 / period)
    return tr.ewm(alpha=1.0 / float(period), adjust=False, min_periods=1).mean()


def true_range(df: pd.DataFrame) -> pd.Series:
    high = pd.Series(df["high"], dtype="float64")
    low = pd.Series(df["low"], dtype="float64")
    close = pd.Series(df["close"], dtype="float64")
    prev_close = close.shift(1)
    return pd.concat([(high - low).abs(), (high - prev_close).abs(), (low - prev_close).abs()], axis=1).max(axis=1)


def annualization_periods(freq: str | pd.Timedelta) -> float:
    """Number of bars per year for Sharpe/Sortino annualization (24/7 market)."""

    if isinstance(freq, pd.Timedelta):
        seconds = freq.total_seconds()
    else:
        try:
            _, seconds = parse_timeframe(freq)
        except ValueError:
            delta = pd.Timedelta(freq)
            seconds = delta.total_seconds()
    if seconds <= 0:
        return 0.0
    return 365.0 * 24.0 * 60.0 * 60.0 / seconds


def floor_timestamp(ts, timeframe: str) -> pd.Timestamp:
    return align_timestamp_to_timeframe(ts, timeframe)


def infer_symbol_from_path(path: str | Path) -> str:
    stem = Path(path).stem
    cleaned = stem.replace("-", "_")
    parts = [p for p in cleaned.split("_") if p]
    # Common patterns: BTCUSDT_15m, BTCUSDT-15m, btcusdt
    if not parts:
        return "UNKNOWN"
    candidate = parts[0]
    if candidate.isupper() and len(candidate) >= 5:
        return candidate
    return candidate.upper() or "UNKNOWN"


def to_jsonable(obj: Any) -> Any:
    """Recursively convert pandas/numpy/dataclass objects to strict JSON values.

    Non-finite floats become ``None`` because ``NaN`` and ``Infinity`` are not
    valid JSON.
    """

    if obj is None or isinstance(obj, (str, bool)):
        return obj
    if isinstance(obj, (int, np.integer)):
        return int(obj)
    if isinstance(obj, (float, np.floating)):
        f = float(obj)
        return f if math.isfinite(f) else None
    if isinstance(obj, (pd.Timestamp, datetime, date)):
        ts = pd.Timestamp(obj)
        if ts.tzinfo is None:
            ts = ts.tz_localize("UTC")
        else:
            ts = ts.tz_convert("UTC")
        return ts.isoformat().replace("+00:00", "Z")
    if isinstance(obj, pd.Timedelta):
        return str(obj)
    if isinstance(obj, pd.Series):
        return [to_jsonable(v) for v in obj.tolist()]
    if isinstance(obj, pd.Index):
        return [to_jsonable(v) for v in obj.tolist()]
    if isinstance(obj, np.ndarray):
        return [to_jsonable(v) for v in obj.tolist()]
    if is_dataclass(obj) and not isinstance(obj, type):
        return {k: to_jsonable(v) for k, v in asdict(obj).items()}
    if isinstance(obj, dict):
        return {str(k): to_jsonable(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple, set)):
        return [to_jsonable(v) for v in obj]
    if isinstance(obj, Path):
        return str(obj)
    return obj


def clean_ohlcv_frame(df: pd.DataFrame) -> pd.DataFrame:
    """Return a copy with canonical column order and a RangeIndex."""

    out = df.copy()
    out = out.loc[:, [c for c in OHLCV_COLUMNS if c in out.columns] + [c for c in out.columns if c not in OHLCV_COLUMNS]]
    out = out.reset_index(drop=True)
    return out


def timestamp_iso(ts) -> str:
    return to_jsonable(ts)


def chunks(items: Iterable[Any], size: int):
    bucket = []
    for item in items:
        bucket.append(item)
        if len(bucket) >= size:
            yield bucket
            bucket = []
    if bucket:
        yield bucket
