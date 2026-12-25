"""Nine-factor weighted confluence scorer."""

from __future__ import annotations

from typing import Dict, Mapping, Optional

import numpy as np
import pandas as pd

from .config import DEFAULT_FACTOR_WEIGHTS, FACTOR_NAMES, Config
from .utils import atr as compute_atr


class ConfluenceScorer:
    """Combine nine independent context factors into a score in ``[-1, 1]``.

    Each raw factor is ``-1``, ``0`` or ``+1``. The final score is the
    weight-normalised sum, so adding/removing weights never breaks the range.
    All inputs must already be causal (the pipeline feeds HTF values that were
    merged with ``merge_asof`` by ``available_at`` and factors computed online).
    """

    def __init__(
        self,
        config: Optional[Config] = None,
        weights: Optional[Mapping[str, float]] = None,
    ) -> None:
        self.config = config or Config()
        raw_weights = dict(weights if weights is not None else self.config.factor_weights)
        self.weights: Dict[str, float] = {name: float(raw_weights.get(name, 0.0)) for name in FACTOR_NAMES}
        unknown = set(raw_weights) - set(FACTOR_NAMES)
        if unknown:
            raise ValueError(f"unknown confluence factor(s): {sorted(unknown)}")
        if any(w < 0 for w in self.weights.values()):
            raise ValueError("factor weights must be non-negative")
        self._weight_total = sum(self.weights.values())
        if self._weight_total <= 0:
            raise ValueError("at least one factor weight must be positive")

    # ------------------------------------------------------------------ factors
    @staticmethod
    def compute_factors(features: pd.DataFrame) -> pd.DataFrame:
        """Return a DataFrame with one column per factor (values -1, 0, +1)."""

        n = len(features)
        idx = features.index

        def col(name: str, default: float = 0.0) -> pd.Series:
            if name in features.columns:
                return pd.to_numeric(features[name], errors="coerce").astype(float)
            return pd.Series(default, index=idx, dtype=float)

        close = col("close")
        open_ = col("open")
        volume = col("volume")
        atr_series = col("atr") if "atr" in features.columns else compute_atr(features, 14).astype(float)

        factors = pd.DataFrame(index=idx)

        # 1) HTF trend: LTF close vs completed HTF EMA20
        htf_ema20 = col("htf_ema20", np.nan)
        htf_trend = pd.Series(0.0, index=idx)
        valid = close.notna() & htf_ema20.notna()
        htf_trend[valid] = np.where(close[valid] > htf_ema20[valid], 1.0, -1.0)
        factors["htf_trend"] = htf_trend

        # 2) HTF candle: direction of the last completed HTF candle
        htf_close = col("htf_close", np.nan)
        htf_open = col("htf_open", np.nan)
        candle = pd.Series(0.0, index=idx)
        valid = htf_close.notna() & htf_open.notna()
        candle[valid] = np.where(htf_close[valid] > htf_open[valid], 1.0, -1.0)
        candle[valid & (htf_close == htf_open)] = 0.0
        factors["htf_candle"] = candle

        # 3) Dealing-range position: discount is bullish (+1), premium bearish (-1)
        if "range_factor" in features.columns:
            range_pos = col("range_factor").clip(-1, 1)
        elif "zone" in features.columns:
            zone = features["zone"].astype(str)
            range_pos = pd.Series(np.where(zone == "discount", 1.0, np.where(zone == "premium", -1.0, 0.0)), index=idx)
        else:
            range_pos = pd.Series(0.0, index=idx)
        factors["range_position"] = range_pos

        # 4) Liquidity sweep (+1 sell-side sweep, -1 buy-side sweep)
        factors["liquidity_sweep"] = col("sweep_factor").clip(-1, 1)

        # 5) Fair value gap direction of latest active gap
        factors["fvg"] = col("fvg_factor").clip(-1, 1)

        # 6) Order block direction of latest active block
        factors["order_block"] = col("ob_factor").clip(-1, 1)

        # 7) Market structure trend
        factors["structure"] = col("structure_trend").clip(-1, 1)

        # 8) Momentum: 10-bar ROC relative to ATR (threshold = 0.25 ATR)
        roc10 = close.pct_change(10)
        atr_pct = (atr_series / close.replace(0.0, np.nan)).replace([np.inf, -np.inf], np.nan)
        threshold = 0.25 * atr_pct
        momentum = pd.Series(0.0, index=idx)
        up = roc10.notna() & threshold.notna() & (roc10 > threshold)
        down = roc10.notna() & threshold.notna() & (roc10 < -threshold)
        momentum[up] = 1.0
        momentum[down] = -1.0
        factors["momentum"] = momentum

        # 9) Volume: conviction only when volume >= 1.2x its 20-bar average
        vol_ma = volume.rolling(window=20, min_periods=5).mean()
        ratio = volume / vol_ma.replace(0.0, np.nan)
        direction = np.sign(close - open_).fillna(0.0)
        high_conviction = (ratio >= 1.2) & (direction != 0)
        volume_factor = pd.Series(0.0, index=idx)
        volume_factor[high_conviction] = direction[high_conviction]
        factors["volume"] = volume_factor

        return factors.loc[:, list(FACTOR_NAMES)].astype(float).fillna(0.0)

    # ------------------------------------------------------------------ scoring
    def weighted_score(self, factors: Mapping[str, float]) -> float:
        total = sum(self.weights[name] * float(factors.get(name, 0.0)) for name in FACTOR_NAMES)
        return float(np.clip(total / self._weight_total, -1.0, 1.0))

    def score(self, features: pd.DataFrame) -> pd.DataFrame:
        """Return factor columns plus weighted ``score`` for every bar."""

        factors = self.compute_factors(features)
        weights = np.array([self.weights[name] for name in FACTOR_NAMES], dtype=float)
        raw = factors.to_numpy(dtype=float) @ weights
        score = np.clip(raw / self._weight_total, -1.0, 1.0)
        result = factors.copy()
        result["score"] = score
        return result

    def score_row(self, factors: Mapping[str, float]) -> tuple[float, Dict[str, float]]:
        clean = {name: float(np.clip(factors.get(name, 0.0), -1.0, 1.0)) for name in FACTOR_NAMES}
        return self.weighted_score(clean), clean


__all__ = ["ConfluenceScorer", "DEFAULT_FACTOR_WEIGHTS", "FACTOR_NAMES"]
