"""Fractal swing-high / swing-low detection (confirmed, never repainting)."""

from __future__ import annotations

from typing import List, Optional

import numpy as np
import pandas as pd
from numpy.lib.stride_tricks import sliding_window_view

from .config import Config
from .native import get_native
from .types import Swing


def _python_fractals(high: np.ndarray, low: np.ndarray, lookback: int) -> tuple[List[int], List[int]]:
    n = len(high)
    width = 2 * int(lookback) + 1
    if n < width or lookback < 1:
        return [], []
    high_windows = sliding_window_view(high, width)
    low_windows = sliding_window_view(low, width)
    center = int(lookback)

    h_center = high_windows[:, center]
    l_center = low_windows[:, center]
    # Strictly the highest / lowest value in the window: ties are ignored so a
    # flat top never produces duplicate, ambiguous swing points.
    high_is_max = (h_center == high_windows.max(axis=1)) & (
        (high_windows == h_center[:, None]).sum(axis=1) == 1
    )
    low_is_min = (l_center == low_windows.min(axis=1)) & (
        (low_windows == l_center[:, None]).sum(axis=1) == 1
    )
    offset = int(lookback)
    high_indices = [int(i + offset) for i in np.flatnonzero(high_is_max)]
    low_indices = [int(i + offset) for i in np.flatnonzero(low_is_min)]
    return high_indices, low_indices


def detect_swings(
    df: pd.DataFrame,
    lookback: int = 5,
    *,
    use_rust: Optional[bool] = None,
    config: Optional[Config] = None,
    max_age: Optional[int] = None,
) -> List[Swing]:
    """Detect confirmed fractal swing highs and lows.

    A swing at bar ``i`` is only confirmed at ``i + lookback`` once ``lookback``
    subsequent bars have closed. The returned ``confirmed_at`` therefore never
    precedes the evidence; downstream code can safely filter
    ``confirmed_at <= t`` to avoid lookahead.
    """

    lookback = int(config.swing_lookback if config is not None else lookback)
    if lookback < 1:
        raise ValueError("lookback must be >= 1")
    if df is None or len(df) == 0:
        return []
    high = df["high"].to_numpy(dtype=np.float64)
    low = df["low"].to_numpy(dtype=np.float64)
    n = len(df)
    if n < 2 * lookback + 1:
        return []

    flag = config.use_rust if config is not None and use_rust is None else bool(use_rust)
    result = None
    if flag:
        native = get_native()
        if native is not None and hasattr(native, "detect_swings"):
            try:
                h_idx, l_idx = native.detect_swings(high.tolist(), low.tolist(), lookback)
                result = ([int(i) for i in h_idx], [int(i) for i in l_idx])
            except Exception:  # pragma: no cover - defensive native fallback
                result = None
    if result is None:
        result = _python_fractals(high, low, lookback)
    high_idx, low_idx = result

    timestamps = df["timestamp"]
    swings: List[Swing] = []
    for i in high_idx:
        if 0 < i < n:
            swings.append(
                Swing(index=i, timestamp=pd.Timestamp(timestamps.iloc[i]), price=float(high[i]),
                      kind="high", confirmed_at=min(n - 1, i + lookback))
            )
    for i in low_idx:
        if 0 < i < n:
            swings.append(
                Swing(index=i, timestamp=pd.Timestamp(timestamps.iloc[i]), price=float(low[i]),
                      kind="low", confirmed_at=min(n - 1, i + lookback))
            )
    swings.sort(key=lambda s: (s.index, s.kind))
    if max_age is not None and max_age >= 0:
        cutoff = n - 1 - int(max_age)
        swings = [s for s in swings if s.index >= cutoff]
    return swings


def swing_highs(swings: List[Swing]) -> List[Swing]:
    return [s for s in swings if s.kind == "high"]


def swing_lows(swings: List[Swing]) -> List[Swing]:
    return [s for s in swings if s.kind == "low"]


__all__ = ["detect_swings", "swing_highs", "swing_lows"]
