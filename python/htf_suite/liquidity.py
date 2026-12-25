"""Liquidity pools (equal highs / equal lows) and liquidity sweeps."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import List, Optional

import numpy as np
import pandas as pd

from .config import Config
from .types import LiquidityLevel, Sweep, Swing


@dataclass
class _Cluster:
    """A causal liquidity pool anchored at its first swing price.

    Future touches increase ``touches`` / ``last_index`` but never move the
    anchor price or the initial confirmation bar. That keeps sweeps detected
    earlier identical when more data arrives (anti-repaint).
    """

    side: str
    anchor: float
    touches: int
    first_index: int
    last_index: int
    first_confirmed_at: int
    confirmed_at: Optional[int] = None
    min_touches: int = 2
    members: List[Swing] = field(default_factory=list)


def cluster_liquidity(
    swings: List[Swing],
    *,
    tolerance_pct: float = 0.10,
    min_touches: int = 2,
    config: Optional[Config] = None,
) -> List[LiquidityLevel]:
    """Cluster swing highs (buy-side) and swing lows (sell-side) into levels.

    Each pool is anchored at its first swing's price. A later swing joins the
    nearest same-side pool whose anchor is within ``tolerance_pct`` percent.
    A pool becomes a confirmed liquidity level as soon as it has ``min_touches``
    members; later members only raise ``touches`` and ``last_index``. This
    causal anchoring guarantees that levels and sweeps do not repaint.
    """

    tolerance_pct = float(config.liquidity_tolerance_pct if config is not None else tolerance_pct)
    min_touches = max(2, int(config.liquidity_min_touches if config is not None else min_touches))
    tol = max(0.0, tolerance_pct) / 100.0

    clusters: List[_Cluster] = []
    for swing in sorted(swings, key=lambda s: (s.index, s.kind)):
        if swing.kind not in {"high", "low"}:
            continue
        side = "buy" if swing.kind == "high" else "sell"
        best: Optional[_Cluster] = None
        best_dist = float("inf")
        for cluster in clusters:
            if cluster.side != side:
                continue
            dist = abs(swing.price - cluster.anchor) / max(cluster.anchor, 1e-12)
            if dist <= tol + 1e-12 and dist < best_dist:
                best = cluster
                best_dist = dist
        if best is None:
            clusters.append(
                _Cluster(
                    side=side,
                    anchor=float(swing.price),
                    touches=1,
                    first_index=int(swing.index),
                    last_index=int(swing.index),
                    first_confirmed_at=int(swing.confirmed_at),
                    confirmed_at=None,
                    min_touches=min_touches,
                    members=[swing],
                )
            )
        else:
            best.touches += 1
            best.last_index = max(best.last_index, int(swing.index))
            best.members.append(swing)
            if best.confirmed_at is None and best.touches >= min_touches:
                # The pool becomes knowable only once the qualifying touch is confirmed.
                best.confirmed_at = max(int(swing.confirmed_at), best.first_confirmed_at)

    levels: List[LiquidityLevel] = []
    for cluster in clusters:
        if cluster.touches >= min_touches:
            levels.append(
                LiquidityLevel(
                    price=float(cluster.anchor),
                    touches=int(cluster.touches),
                    first_index=int(cluster.first_index),
                    last_index=int(cluster.last_index),
                    side=cluster.side,
                    swept=False,
                    confirmed_at=int(cluster.confirmed_at) if cluster.confirmed_at is not None else int(cluster.first_confirmed_at),
                )
            )
    levels.sort(key=lambda lv: (lv.first_index, lv.price))
    return levels


def detect_sweeps(
    df: pd.DataFrame,
    levels: List[LiquidityLevel],
    *,
    config: Optional[Config] = None,
) -> List[Sweep]:
    """Detect wick breaches of confirmed liquidity levels that close back (reclaim).

    Buy-side levels (above price) are swept when ``high > level`` but
    ``close < level``. Sell-side levels are swept when ``low < level`` but
    ``close > level``. Scanning starts at the bar where the level first became
    confirmed, so future touches can never create or invalidate a past sweep.
    Each level is swept at most once; ``swept`` / ``swept_at`` are updated.
    """

    sweeps: List[Sweep] = []
    if len(df) == 0 or not levels:
        return sweeps
    high = df["high"].to_numpy(dtype=np.float64)
    low = df["low"].to_numpy(dtype=np.float64)
    close = df["close"].to_numpy(dtype=np.float64)
    timestamps = df["timestamp"]
    n = len(df)

    for level in levels:
        start = level.confirmed_at if level.confirmed_at is not None else level.last_index + 1
        start = max(int(start), int(level.first_index) + 1)
        if start >= n:
            continue
        for j in range(start, n):
            if level.side == "buy":
                if high[j] > level.price and close[j] < level.price:
                    level.swept = True
                    level.swept_at = int(j)
                    sweeps.append(
                        Sweep(
                            index=int(j),
                            timestamp=pd.Timestamp(timestamps.iloc[j]),
                            level=float(level.price),
                            side="buy",
                            wick_extreme=float(high[j]),
                            close=float(close[j]),
                            reclaimed=True,
                        )
                    )
                    break
            else:
                if low[j] < level.price and close[j] > level.price:
                    level.swept = True
                    level.swept_at = int(j)
                    sweeps.append(
                        Sweep(
                            index=int(j),
                            timestamp=pd.Timestamp(timestamps.iloc[j]),
                            level=float(level.price),
                            side="sell",
                            wick_extreme=float(low[j]),
                            close=float(close[j]),
                            reclaimed=True,
                        )
                    )
                    break
    sweeps.sort(key=lambda s: s.index)
    return sweeps


def sweep_factor_series(sweeps: List[Sweep], n: int, *, lookback: int = 30) -> np.ndarray:
    """+1 after a recent sell-side sweep, -1 after a recent buy-side sweep."""

    factor = np.zeros(n, dtype=float)
    if not sweeps or n <= 0:
        return factor
    ordered = sorted(sweeps, key=lambda s: s.index)
    idx = 0
    active: List[Sweep] = []
    for t in range(n):
        while idx < len(ordered) and ordered[idx].index <= t:
            active.append(ordered[idx])
            idx += 1
        active = [s for s in active if t - s.index <= lookback]
        if active:
            latest = active[-1]
            factor[t] = 1.0 if latest.side == "sell" else -1.0
    return factor


__all__ = ["cluster_liquidity", "detect_sweeps", "sweep_factor_series"]
