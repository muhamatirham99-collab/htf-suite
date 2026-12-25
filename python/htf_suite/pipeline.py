"""End-to-end deterministic analysis pipeline."""

from __future__ import annotations

import uuid
from typing import Any, Dict, Mapping, Optional

import numpy as np
import pandas as pd

from .backtest import Backtest
from .config import FACTOR_COLUMNS, Config
from .confluence import ConfluenceScorer
from .data import DataLoader
from .fvg import active_fvgs, detect_fvg, fvg_factor_series
from .htf import htf_ready_mask, prepare_htf
from .liquidity import cluster_liquidity, detect_sweeps, sweep_factor_series
from .metrics import compute_stats
from .order_blocks import active_order_blocks, detect_order_blocks, order_block_factor_series
from .premium_discount import dealing_range_features, latest_dealing_range
from .signals import SignalGenerator
from .structure import detect_structure
from .swings import detect_swings
from .utils import atr, to_jsonable
from .version import __version__


def run_pipeline(
    df: pd.DataFrame,
    config: Optional[Config | Mapping[str, Any]] = None,
    *,
    include_backtest: bool = True,
    validate: bool = True,
    symbol: Optional[str] = None,
    run_id: Optional[str] = None,
    scorer: Optional[ConfluenceScorer] = None,
) -> Dict[str, Any]:
    """Run the full HTF analysis pipeline.

    Steps: data validation -> HTF resample & causal merge -> swings -> market
    structure -> order blocks -> FVGs -> liquidity & sweeps -> dealing range ->
    nine-factor confluence -> signals -> ATR backtest -> metrics.

    Everything is deterministic for a given dataframe, config and seed. No
    component reads a bar later than the bar being evaluated.
    """

    if isinstance(config, Mapping):
        cfg = Config.from_dict(config)
    else:
        cfg = config or Config()
    if not isinstance(cfg, Config):
        raise TypeError("config must be a Config, mapping, or None")

    data = DataLoader.validate(df, auto_fix=True) if validate else df.reset_index(drop=True).copy()
    data = data.reset_index(drop=True)
    n = len(data)
    if n == 0:
        raise ValueError("cannot analyze empty data")

    # 1) HTF candles merged by their completion time (anti-repaint core).
    merged, htf_df = prepare_htf(data, cfg)

    # 2) LTF ATR used by structure strength, momentum and the backtest.
    merged["atr"] = atr(merged, cfg.atr_period).to_numpy(dtype=float)

    # 3) Swings & market structure (only confirmed swings are ever consulted).
    swings = detect_swings(merged, config=cfg)
    structure_events, structure_trend = detect_structure(
        merged, swings, atr_series=merged["atr"]
    )

    # 4) Order blocks with causal active-block scoring.
    order_blocks = detect_order_blocks(merged, config=cfg)
    ob_factor = order_block_factor_series(order_blocks, n, max_age=cfg.ob_max_age)

    # 5) Fair value gaps with causal fill tracking.
    fvgs = detect_fvg(merged, config=cfg)
    fvg_factor = fvg_factor_series(fvgs, n, max_age=cfg.fvg_max_age)

    # 6) Liquidity pools & sweeps (causal anchored clusters).
    liquidity_levels = cluster_liquidity(swings, config=cfg)
    sweeps = detect_sweeps(merged, liquidity_levels, config=cfg)
    sweep_factor = sweep_factor_series(sweeps, n, lookback=cfg.sweep_lookback)

    # 7) Dealing range / premium-discount.
    dr = dealing_range_features(merged, lookback=cfg.dealing_range_lookback)
    merged["dealing_high"] = dr["dealing_high"].to_numpy(dtype=float)
    merged["dealing_low"] = dr["dealing_low"].to_numpy(dtype=float)
    merged["dealing_eq"] = dr["dealing_eq"].to_numpy(dtype=float)
    merged["position_pct"] = dr["position_pct"].to_numpy(dtype=float)
    merged["zone"] = dr["zone"].to_numpy()
    merged["range_factor"] = dr["range_factor"].to_numpy(dtype=float)

    features = merged.copy()
    features["structure_trend"] = structure_trend
    features["ob_factor"] = ob_factor
    features["fvg_factor"] = fvg_factor
    features["sweep_factor"] = sweep_factor

    # 8) Confluence scoring. Raw factors use FACTOR_COLUMNS so that the
    # "volume" factor never overwrites the OHLCV volume column.
    scorer = scorer or ConfluenceScorer(cfg)
    scored = scorer.score(features)
    for col in scored.columns:
        target = "score" if col == "score" else FACTOR_COLUMNS[col]
        features[target] = scored[col].to_numpy()

    # 9) Signal generation; no signal until a completed HTF candle exists.
    ready = htf_ready_mask(merged)
    signals, df_signals = SignalGenerator(cfg).generate(features, htf_ready=ready)

    # 10) Backtest + metrics.
    if include_backtest:
        bt = Backtest(cfg).run(df_signals, signals=signals)
        trades = bt["trades"]
        equity_curve = bt["equity_curve"]
    else:
        trades = []
        equity_curve = np.full(n, float(cfg.initial_equity), dtype=float)
    stats = compute_stats(
        trades,
        equity_curve,
        initial_equity=cfg.initial_equity,
        freq=cfg.ltf,
    )

    dealing_range = latest_dealing_range(merged, cfg.dealing_range_lookback)
    rid = run_id or uuid.uuid4().hex[:12]
    resolved_symbol = symbol or data.attrs.get("symbol") or "UNKNOWN"

    summary = {
        "n_bars": int(n),
        "n_htf_bars": int(len(htf_df)),
        "n_swings": int(len(swings)),
        "n_signals": int(len(signals)),
        "n_long_signals": int(sum(1 for s in signals if s.direction == "long")),
        "n_short_signals": int(sum(1 for s in signals if s.direction == "short")),
        "n_trades": int(len(trades)),
        "n_structure_events": int(len(structure_events)),
        "n_order_blocks": int(len(order_blocks)),
        "n_fvgs": int(len(fvgs)),
        "n_liquidity_levels": int(len(liquidity_levels)),
        "n_sweeps": int(len(sweeps)),
        "n_active_order_blocks": int(len(active_order_blocks(order_blocks, n, cfg.ob_max_age))),
        "n_active_fvgs": int(len(active_fvgs(fvgs, n, cfg.fvg_max_age))),
    }

    return {
        "run_id": rid,
        "status": "completed",
        "meta": {
            "version": __version__,
            "run_id": rid,
            "symbol": resolved_symbol,
            "ltf": cfg.ltf,
            "htf": cfg.htf,
            "engine": "python-fallback" if not cfg.use_rust else "auto",
        },
        "config": cfg.to_dict(),
        "summary": summary,
        "dealing_range": dealing_range.to_dict(),
        "stats": stats,
        "signals": signals,
        "trades": trades,
        "swings": swings,
        "structure_events": structure_events,
        "order_blocks": order_blocks,
        "fvgs": fvgs,
        "liquidity_levels": liquidity_levels,
        "sweeps": sweeps,
        "df": features,
        "df_signals": df_signals,
        "df_htf": htf_df,
        "equity_curve": equity_curve,
        "equity_timestamps": df_signals["timestamp"].reset_index(drop=True),
    }


def build_payload(result: Mapping[str, Any]) -> Dict[str, Any]:
    """Serialize a pipeline result into the API/report JSON shape (strict JSON)."""

    payload = {
        "run_id": result["run_id"],
        "status": result.get("status", "completed"),
        "meta": result.get("meta", {}),
        "config": result.get("config", {}),
        "summary": result.get("summary", {}),
        "dealing_range": result.get("dealing_range", {}),
        "stats": result.get("stats", {}),
        "signals": [s.to_dict() if hasattr(s, "to_dict") else to_jsonable(s) for s in result.get("signals", [])],
        "trades": [t.to_dict() if hasattr(t, "to_dict") else to_jsonable(t) for t in result.get("trades", [])],
        "structure_events": [e.to_dict() for e in result.get("structure_events", [])],
        "order_blocks": [o.to_dict() for o in result.get("order_blocks", [])],
        "fvgs": [f.to_dict() for f in result.get("fvgs", [])],
        "liquidity_levels": [lv.to_dict() for lv in result.get("liquidity_levels", [])],
        "sweeps": [sw.to_dict() for sw in result.get("sweeps", [])],
    }
    # Compact OHLCV series for dashboard charts (kept out of the CLI exports).
    df = result.get("df")
    candles: list = []
    if df is not None and len(df):
        cols = [c for c in ("timestamp", "open", "high", "low", "close", "volume") if c in df.columns]
        if "timestamp" in cols:
            candles = to_jsonable(df[cols].to_dict(orient="records"))
    payload["candles"] = candles
    return to_jsonable(payload)


__all__ = ["run_pipeline", "build_payload"]
