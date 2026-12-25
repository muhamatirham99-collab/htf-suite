"""Signal generation from confluence scores with cooldown enforcement."""

from __future__ import annotations

from typing import List, Optional, Tuple

import numpy as np
import pandas as pd

from .config import FACTOR_COLUMNS, FACTOR_NAMES, Config
from .confluence import ConfluenceScorer
from .types import Signal


class SignalGenerator:
    """Turn a scored feature frame into long/short signals.

    A signal at bar ``i`` uses only information available at the close of bar
    ``i``. Backtests therefore enter at the open of bar ``i + 1``.
    """

    def __init__(self, config: Optional[Config] = None) -> None:
        self.config = config or Config()

    def _ready_mask(self, df: pd.DataFrame, htf_ready: Optional[pd.Series]) -> pd.Series:
        if htf_ready is not None:
            return pd.Series(htf_ready, index=df.index).fillna(False).astype(bool)
        needed = [c for c in ("htf_close", "htf_ema20") if c in df.columns]
        if needed:
            return df[needed].notna().all(axis=1)
        if "htf_ready" in df.columns:
            return df["htf_ready"].fillna(False).astype(bool)
        return pd.Series(True, index=df.index)

    def generate(
        self,
        df_scored: pd.DataFrame,
        htf_ready: Optional[pd.Series] = None,
    ) -> Tuple[List[Signal], pd.DataFrame]:
        """Return ``(signals, df_signals)``.

        ``df_scored`` must contain a ``score`` column (from ``ConfluenceScorer``)
        and optionally the nine factor columns.
        """

        if "score" not in df_scored.columns:
            raise ValueError("df_scored must contain a 'score' column; run ConfluenceScorer.score() first")
        cfg = self.config
        out = df_scored.copy()
        ready = self._ready_mask(out, htf_ready).to_numpy(dtype=bool)
        scores = pd.to_numeric(out["score"], errors="coerce").fillna(0.0).to_numpy(dtype=float)
        n = len(out)

        long_sig = np.zeros(n, dtype=bool)
        short_sig = np.zeros(n, dtype=bool)
        labels = np.full(n, "", dtype=object)
        signals: List[Signal] = []

        timestamps = out["timestamp"] if "timestamp" in out.columns else None
        factor_cols_present = all(FACTOR_COLUMNS[name] in out.columns for name in FACTOR_NAMES)
        last_signal_idx = -10**9

        for i in range(n):
            if not ready[i]:
                continue
            if (i - last_signal_idx) <= int(cfg.cooldown_bars) and last_signal_idx >= 0:
                continue
            score = float(scores[i])
            direction: Optional[str] = None
            if score >= cfg.confluence_threshold:
                direction = "long"
            elif score <= -cfg.confluence_threshold:
                direction = "short"
            if direction is None:
                continue

            long_sig[i] = direction == "long"
            short_sig[i] = direction == "short"
            labels[i] = direction
            last_signal_idx = i
            factors = {}
            if factor_cols_present:
                for name in FACTOR_NAMES:
                    value = out[FACTOR_COLUMNS[name]].iloc[i]
                    factors[name] = float(value) if pd.notna(value) else 0.0
            ts = pd.Timestamp(timestamps.iloc[i]) if timestamps is not None else pd.Timestamp(i, unit="s", tz="UTC")
            signals.append(
                Signal(index=i, timestamp=ts, direction=direction, score=score, factors=factors)
            )

        out["long_signal"] = long_sig
        out["short_signal"] = short_sig
        out["signal"] = labels
        return signals, out


def generate_signals(
    df_scored: pd.DataFrame,
    config: Optional[Config] = None,
    htf_ready: Optional[pd.Series] = None,
) -> Tuple[List[Signal], pd.DataFrame]:
    return SignalGenerator(config).generate(df_scored, htf_ready=htf_ready)


def signals_to_frame(signals: List[Signal]) -> pd.DataFrame:
    rows = []
    for s in signals:
        row = {"bar_index": s.index, "timestamp": s.timestamp, "direction": s.direction, "score": s.score}
        row.update({f"factor_{k}": v for k, v in s.factors.items()})
        rows.append(row)
    return pd.DataFrame(rows)


def score_features(features: pd.DataFrame, config: Optional[Config] = None) -> pd.DataFrame:
    """Convenience wrapper returning the original frame + factors + score."""

    cfg = config or Config()
    scored = ConfluenceScorer(cfg).score(features)
    out = features.copy()
    for col in scored.columns:
        target = "score" if col == "score" else FACTOR_COLUMNS[col]
        out[target] = scored[col].to_numpy()
    return out


__all__ = ["SignalGenerator", "generate_signals", "signals_to_frame", "score_features"]
