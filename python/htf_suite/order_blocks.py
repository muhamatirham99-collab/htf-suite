"""Order-block detection and mitigation tracking."""

from __future__ import annotations

from typing import List, Optional

import numpy as np
import pandas as pd

from .config import Config
from .types import OrderBlock


def detect_order_blocks(
    df: pd.DataFrame,
    *,
    lookback: int = 10,
    require_break: bool = True,
    config: Optional[Config] = None,
) -> List[OrderBlock]:
    """Detect bullish and bearish order blocks.

    Pattern (bullish):
      * candle ``i`` is bearish and prints a local low within ``lookback`` bars,
      * candle ``i+1`` is bullish and, when ``require_break`` is set, closes
        above candle ``i``'s body high.

    The order-block zone is candle ``i``'s body ``[close, open]``. It is marked
    mitigated at the first later bar whose wick trades back to the zone mid
    (``(top + bottom) / 2``), starting from ``i + 2`` so the confirming candle
    itself cannot mitigate a fresh block.
    """

    lookback = int(config.ob_lookback if config is not None else lookback)
    require_break = bool(config.ob_require_break if config is not None else require_break)
    lookback = max(2, lookback)
    n = len(df)
    blocks: List[OrderBlock] = []
    if n < 3:
        return blocks

    open_ = df["open"].to_numpy(dtype=np.float64)
    high = df["high"].to_numpy(dtype=np.float64)
    low = df["low"].to_numpy(dtype=np.float64)
    close = df["close"].to_numpy(dtype=np.float64)
    volume = df["volume"].to_numpy(dtype=np.float64)
    timestamps = df["timestamp"]

    for i in range(0, n - 1):
        window_start = max(0, i - lookback + 1)
        is_bearish = close[i] < open_[i]
        is_bullish_next = close[i + 1] > open_[i + 1]
        if is_bearish and is_bullish_next:
            local_low = low[i] <= np.min(low[window_start : i + 1]) and low[i] <= low[i + 1]
            top, bottom = float(open_[i]), float(close[i])
            breaks = close[i + 1] > top
            if local_low and (breaks or not require_break):
                mid = (top + bottom) / 2.0
                mitigated_at: Optional[int] = None
                if i + 2 < n:
                    hits = np.flatnonzero(low[i + 2 :] <= mid)
                    if hits.size:
                        mitigated_at = int(i + 2 + hits[0])
                blocks.append(
                    OrderBlock(
                        index=int(i),
                        timestamp=pd.Timestamp(timestamps.iloc[i]),
                        direction="bullish",
                        top=top,
                        bottom=bottom,
                        mitigated=mitigated_at is not None,
                        volume=float(volume[i]),
                        confirmed_at=int(i + 1),
                        mitigated_at=mitigated_at,
                    )
                )

        is_bullish = close[i] > open_[i]
        is_bearish_next = close[i + 1] < open_[i + 1]
        if is_bullish and is_bearish_next:
            local_high = high[i] >= np.max(high[window_start : i + 1]) and high[i] >= high[i + 1]
            bottom, top = float(open_[i]), float(close[i])
            breaks = close[i + 1] < bottom
            if local_high and (breaks or not require_break):
                mid = (top + bottom) / 2.0
                mitigated_at = None
                if i + 2 < n:
                    hits = np.flatnonzero(high[i + 2 :] >= mid)
                    if hits.size:
                        mitigated_at = int(i + 2 + hits[0])
                blocks.append(
                    OrderBlock(
                        index=int(i),
                        timestamp=pd.Timestamp(timestamps.iloc[i]),
                        direction="bearish",
                        top=top,
                        bottom=bottom,
                        mitigated=mitigated_at is not None,
                        volume=float(volume[i]),
                        confirmed_at=int(i + 1),
                        mitigated_at=mitigated_at,
                    )
                )

    blocks.sort(key=lambda b: (b.index, b.direction))
    return blocks


def _confirmed_at(block: OrderBlock) -> int:
    return int(block.confirmed_at) if block.confirmed_at is not None else int(block.index) + 1


def order_block_factor_series(
    blocks: List[OrderBlock],
    n: int,
    *,
    max_age: int = 300,
) -> np.ndarray:
    """+1/-1/0 series of the most recent active order block at each bar.

    A block is active from its confirmation bar until (but not including) the
    bar where it is mitigated, and no longer than ``max_age`` bars after its
    originating candle. Everything is evaluated causally at each bar.
    """

    factor = np.zeros(n, dtype=float)
    if not blocks or n <= 0:
        return factor
    ordered = sorted(blocks, key=lambda b: (_confirmed_at(b), b.index))
    for t in range(n):
        best: Optional[OrderBlock] = None
        for block in ordered:
            conf = _confirmed_at(block)
            if conf > t:
                break
            if t - block.index > max_age:
                continue
            if block.mitigated_at is not None and t >= block.mitigated_at:
                continue
            if best is None or block.index >= best.index:
                best = block
        if best is not None:
            factor[t] = 1.0 if best.direction == "bullish" else -1.0
    return factor


def active_order_blocks(blocks: List[OrderBlock], n: int, max_age: int = 300) -> List[OrderBlock]:
    """Blocks still active at the final bar ``n - 1`` (causal state)."""

    if n <= 0:
        return []
    t = n - 1
    out = []
    for block in blocks:
        if _confirmed_at(block) > t:
            continue
        if t - block.index > max_age:
            continue
        if block.mitigated_at is not None and t >= block.mitigated_at:
            continue
        out.append(block)
    return out


__all__ = ["detect_order_blocks", "order_block_factor_series", "active_order_blocks"]
