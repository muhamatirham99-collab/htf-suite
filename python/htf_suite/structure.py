"""Market structure: Break of Structure (BOS) and Change of Character (CHoCH)."""

from __future__ import annotations

from typing import Dict, List, Optional

import numpy as np
import pandas as pd

from .types import StructureEvent, Swing
from .utils import clamp


def _empty_trend(n: int) -> np.ndarray:
    return np.zeros(n, dtype=float)


def detect_structure(
    df: pd.DataFrame,
    swings: List[Swing],
    *,
    atr_series: Optional[pd.Series] = None,
) -> tuple[List[StructureEvent], np.ndarray]:
    """Detect BOS / CHoCH events using closes and *confirmed* swings only.

    Returns ``(events, trend_factor)`` where ``trend_factor[t]`` is ``+1`` for a
    bullish trend, ``-1`` for bearish and ``0`` before the first break. A swing
    becomes usable only at its ``confirmed_at`` bar, so no future information
    can leak into an earlier event.
    """

    n = len(df)
    if n == 0:
        return [], _empty_trend(0)

    closes = df["close"].to_numpy(dtype=np.float64)
    highs = df["high"].to_numpy(dtype=np.float64)
    lows = df["low"].to_numpy(dtype=np.float64)
    timestamps = df["timestamp"]

    if atr_series is not None:
        atr_values = np.asarray(atr_series, dtype=np.float64)
        if len(atr_values) != n:
            atr_values = np.resize(atr_values, n)
    else:
        atr_values = None

    confirms_high: Dict[int, List[Swing]] = {}
    confirms_low: Dict[int, List[Swing]] = {}
    for s in swings:
        c = int(s.confirmed_at)
        if c < 0 or c >= n:
            continue
        (confirms_high if s.kind == "high" else confirms_low).setdefault(c, []).append(s)

    trend = "neutral"
    latest_high: Optional[Swing] = None
    latest_low: Optional[Swing] = None
    high_broken = low_broken = True
    events: List[StructureEvent] = []
    trend_factor = np.zeros(n, dtype=float)

    for t in range(n):
        new_highs = confirms_high.get(t)
        if new_highs:
            candidate = max(new_highs, key=lambda s: s.index)
            if latest_high is None or candidate.index >= latest_high.index:
                latest_high = candidate
                high_broken = False
        new_lows = confirms_low.get(t)
        if new_lows:
            candidate = max(new_lows, key=lambda s: s.index)
            if latest_low is None or candidate.index >= latest_low.index:
                latest_low = candidate
                low_broken = False

        close = closes[t]
        if latest_high is not None and not high_broken and close > latest_high.price:
            kind = "CHoCH" if trend == "bear" else "BOS"
            denom = (atr_values[t] if atr_values is not None and np.isfinite(atr_values[t]) and atr_values[t] > 0
                     else max(highs[t] - lows[t], close * 0.001, 1e-9))
            strength = clamp((close - latest_high.price) / denom, 0.0, 1.0)
            events.append(
                StructureEvent(
                    index=t,
                    timestamp=pd.Timestamp(timestamps.iloc[t]),
                    kind=kind,
                    direction="up",
                    broken_level=float(latest_high.price),
                    strength=float(strength),
                )
            )
            high_broken = True
            trend = "bull"

        if latest_low is not None and not low_broken and close < latest_low.price:
            kind = "CHoCH" if trend == "bull" else "BOS"
            denom = (atr_values[t] if atr_values is not None and np.isfinite(atr_values[t]) and atr_values[t] > 0
                     else max(highs[t] - lows[t], close * 0.001, 1e-9))
            strength = clamp((latest_low.price - close) / denom, 0.0, 1.0)
            events.append(
                StructureEvent(
                    index=t,
                    timestamp=pd.Timestamp(timestamps.iloc[t]),
                    kind=kind,
                    direction="down",
                    broken_level=float(latest_low.price),
                    strength=float(strength),
                )
            )
            low_broken = True
            trend = "bear"

        trend_factor[t] = 1.0 if trend == "bull" else (-1.0 if trend == "bear" else 0.0)

    events.sort(key=lambda e: e.index)
    return events, trend_factor


def structure_bias(events: List[StructureEvent]) -> str:
    """Return the latest structural bias: ``bull``, ``bear`` or ``neutral``."""

    if not events:
        return "neutral"
    return "bull" if events[-1].direction == "up" else "bear"


def latest_event(events: List[StructureEvent], at_index: Optional[int] = None) -> Optional[StructureEvent]:
    if at_index is None:
        return events[-1] if events else None
    eligible = [e for e in events if e.index <= at_index]
    return eligible[-1] if eligible else None


__all__ = ["detect_structure", "structure_bias", "latest_event"]
