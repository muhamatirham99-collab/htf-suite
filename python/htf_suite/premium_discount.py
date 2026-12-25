"""Premium / equilibrium / discount classification inside a dealing range."""

from __future__ import annotations

from typing import Optional

import numpy as np
import pandas as pd

from .config import Config
from .types import DealingRange


def dealing_range_features(df: pd.DataFrame, lookback: int = 80) -> pd.DataFrame:
    """Vectorized rolling dealing range for every bar (causal).

    Returns columns ``dealing_high``, ``dealing_low``, ``dealing_eq``,
    ``position_pct`` (0 = range low, 1 = range high), ``zone`` and
    ``range_factor`` (+1 discount, -1 premium, 0 equilibrium).
    """

    if lookback < 1:
        raise ValueError("lookback must be >= 1")
    high = pd.Series(df["high"], dtype="float64")
    low = pd.Series(df["low"], dtype="float64")
    close = pd.Series(df["close"], dtype="float64")
    dealing_high = high.rolling(window=int(lookback), min_periods=1).max()
    dealing_low = low.rolling(window=int(lookback), min_periods=1).min()
    dealing_eq = (dealing_high + dealing_low) / 2.0
    width = (dealing_high - dealing_low).replace(0.0, np.nan)
    position = ((close - dealing_low) / width).clip(lower=0.0, upper=1.0).fillna(0.5)
    zone = np.where(position > 0.6, "premium", np.where(position < 0.4, "discount", "equilibrium"))
    factor = np.where(position < 0.4, 1.0, np.where(position > 0.6, -1.0, 0.0))
    return pd.DataFrame(
        {
            "dealing_high": dealing_high.to_numpy(dtype=float),
            "dealing_low": dealing_low.to_numpy(dtype=float),
            "dealing_eq": dealing_eq.to_numpy(dtype=float),
            "position_pct": position.to_numpy(dtype=float),
            "zone": zone,
            "range_factor": factor.astype(float),
        },
        index=df.index,
    )


def latest_dealing_range(
    df: pd.DataFrame,
    lookback: int = 80,
    *,
    config: Optional[Config] = None,
) -> DealingRange:
    """Dealing range state at the final bar of ``df``."""

    if config is not None:
        lookback = config.dealing_range_lookback
    if len(df) == 0:
        raise ValueError("cannot compute a dealing range on empty data")
    features = dealing_range_features(df, lookback=lookback)
    last = features.iloc[-1]
    position = float(last["position_pct"])
    zone = "premium" if position > 0.6 else ("discount" if position < 0.4 else "equilibrium")
    return DealingRange(
        high=float(last["dealing_high"]),
        low=float(last["dealing_low"]),
        equilibrium=float(last["dealing_eq"]),
        position_pct=position,
        zone=zone,
    )


def classify_zone(position_pct: float) -> str:
    if position_pct > 0.6:
        return "premium"
    if position_pct < 0.4:
        return "discount"
    return "equilibrium"


__all__ = ["dealing_range_features", "latest_dealing_range", "classify_zone"]
