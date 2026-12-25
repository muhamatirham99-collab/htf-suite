"""Fair Value Gap (FVG) detection and fill tracking."""

from __future__ import annotations

from typing import List, Optional, Tuple

import numpy as np
import pandas as pd

from .config import Config
from .native import get_native
from .types import FVG
from .utils import clamp


def _candidate_gaps(
    high: np.ndarray,
    low: np.ndarray,
    min_size_pct: float,
    *,
    use_rust: bool,
) -> List[Tuple[int, str, float, float, float]]:
    """Return raw gap candidates ``(index, direction, top, bottom, size_pct)``."""

    if use_rust:
        native = get_native()
        if native is not None and hasattr(native, "detect_fvg"):
            try:
                raw = native.detect_fvg(high.tolist(), low.tolist(), float(min_size_pct))
                out = []
                for item in raw:
                    idx, direction_flag, top, bottom = int(item[0]), int(item[1]), float(item[2]), float(item[3])
                    base = bottom if direction_flag > 0 else top
                    out.append((idx, "bullish" if direction_flag > 0 else "bearish", top, bottom, (top - bottom) / base * 100.0))
                return out
            except Exception:  # pragma: no cover - defensive native fallback
                pass

    out: List[Tuple[int, str, float, float, float]] = []
    n = len(high)
    for i in range(2, n):
        # Bullish FVG: the low of candle i is above the high of candle i-2.
        if low[i] > high[i - 2]:
            bottom = float(high[i - 2])
            top = float(low[i])
            if bottom > 0:
                size_pct = (top - bottom) / bottom * 100.0
                if size_pct >= min_size_pct:
                    out.append((i, "bullish", top, bottom, float(size_pct)))
        # Bearish FVG: the high of candle i is below the low of candle i-2.
        elif high[i] < low[i - 2]:
            top = float(low[i - 2])
            bottom = float(high[i])
            if top > 0:
                size_pct = (top - bottom) / top * 100.0
                if size_pct >= min_size_pct:
                    out.append((i, "bearish", top, bottom, float(size_pct)))
    return out


def detect_fvg(
    df: pd.DataFrame,
    *,
    min_size_pct: float = 0.05,
    config: Optional[Config] = None,
    use_rust: Optional[bool] = None,
) -> List[FVG]:
    """Detect three-candle Fair Value Gaps and track their fill percentage.

    Bullish FVG: ``low[i] > high[i-2]``; zone is ``[high[i-2], low[i]]``.
    Bearish FVG: ``high[i] < low[i-2]``; zone is ``[high[i], low[i-2]]``.
    A gap becomes known at the close of bar ``i``. Fill percentage is measured
    from the amount of subsequent wick penetration into the gap; a gap is fully
    filled once price completely traverses it.
    """

    min_size_pct = float(config.fvg_min_size_pct if config is not None else min_size_pct)
    flag = bool(config.use_rust) if config is not None and use_rust is None else bool(use_rust)
    n = len(df)
    if n < 3:
        return []
    high = df["high"].to_numpy(dtype=np.float64)
    low = df["low"].to_numpy(dtype=np.float64)
    timestamps = df["timestamp"]

    gaps: List[FVG] = []
    for i, direction, top, bottom, size_pct in _candidate_gaps(high, low, min_size_pct, use_rust=flag):
        width = top - bottom
        filled_pct = 0.0
        filled_at: Optional[int] = None
        if width > 0 and i + 1 < n:
            if direction == "bullish":
                # Penetration from the top down; full fill when low <= bottom.
                lowest = float(np.min(low[i + 1 :]))
                filled_pct = clamp((top - lowest) / width, 0.0, 1.0)
                hits = np.flatnonzero(low[i + 1 :] <= bottom)
            else:
                # Penetration from the bottom up; full fill when high >= top.
                highest = float(np.max(high[i + 1 :]))
                filled_pct = clamp((highest - bottom) / width, 0.0, 1.0)
                hits = np.flatnonzero(high[i + 1 :] >= top)
            if hits.size:
                filled_at = int(i + 1 + hits[0])
                filled_pct = 1.0
        gaps.append(
            FVG(
                index=int(i),
                timestamp=pd.Timestamp(timestamps.iloc[i]),
                direction=direction,
                top=float(top),
                bottom=float(bottom),
                filled_pct=float(filled_pct),
                filled_at=filled_at,
                size_pct=float(size_pct),
            )
        )
    return gaps


def fvg_factor_series(gaps: List[FVG], n: int, *, max_age: int = 200) -> np.ndarray:
    """+1/-1/0 series of the latest still-unfilled FVG at every bar."""

    factor = np.zeros(n, dtype=float)
    if not gaps or n <= 0:
        return factor
    ordered = sorted(gaps, key=lambda g: g.index)
    for t in range(n):
        best: Optional[FVG] = None
        for gap in ordered:
            if gap.index > t:
                break
            if t - gap.index > max_age:
                continue
            if gap.filled_at is not None and t >= gap.filled_at:
                continue
            if best is None or gap.index >= best.index:
                best = gap
        if best is not None:
            factor[t] = 1.0 if best.direction == "bullish" else -1.0
    return factor


def active_fvgs(gaps: List[FVG], n: int, max_age: int = 200) -> List[FVG]:
    """Unfilled, non-expired FVGs as of the final bar ``n - 1``."""

    if n <= 0:
        return []
    t = n - 1
    return [
        g for g in gaps
        if g.index <= t and t - g.index <= max_age and (g.filled_at is None or t < g.filled_at)
    ]


__all__ = ["detect_fvg", "fvg_factor_series", "active_fvgs"]
