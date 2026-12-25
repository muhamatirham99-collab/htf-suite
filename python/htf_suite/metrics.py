"""Performance statistics for backtest results."""

from __future__ import annotations

import math
from collections import Counter
from typing import Any, Dict, Iterable, List, Optional

import numpy as np
import pandas as pd

from .config import Config
from .utils import annualization_periods, safe_div


def _get(trade: Any, key: str, default: float = 0.0) -> Any:
    if isinstance(trade, dict):
        return trade.get(key, default)
    return getattr(trade, key, default)


def compute_stats(
    trades: Optional[Iterable[Any]] = None,
    equity_curve: Optional[Iterable[float] | np.ndarray] = None,
    initial_equity: Optional[float] = None,
    freq: str = "15min",
) -> Dict[str, Any]:
    """Compute trade and equity-curve statistics.

    ``profit_factor`` is ``inf`` when there are profitable trades and no losing
    trades (serialization boundaries convert non-finite values to ``None``).
    ``expectancy`` is average PnL per trade in currency; ``avg_r`` is the mean
    R-multiple. ``max_drawdown_pct`` is negative (peak-to-trough).
    """

    trade_list: List[Any] = list(trades or [])
    curve = np.asarray(list(equity_curve) if equity_curve is not None else [], dtype=float)
    if initial_equity is None:
        initial = float(curve[0]) if curve.size else 10_000.0
    else:
        initial = float(initial_equity)
    if curve.size == 0:
        curve = np.array([initial], dtype=float)

    n = len(trade_list)
    pnls = np.array([float(_get(t, "pnl", 0.0)) for t in trade_list], dtype=float)
    r_multiples = np.array([float(_get(t, "r_multiple", 0.0)) for t in trade_list], dtype=float)
    bars_held = np.array([float(_get(t, "bars_held", 0)) for t in trade_list], dtype=float)
    fees = np.array([float(_get(t, "fees", 0.0)) for t in trade_list], dtype=float)

    wins = pnls[pnls > 0]
    losses = pnls[pnls < 0]
    n_wins, n_losses = int(wins.size), int(losses.size)
    win_rate = safe_div(n_wins, n, 0.0)
    gross_profit = float(wins.sum()) if n_wins else 0.0
    gross_loss = float(-losses.sum()) if n_losses else 0.0
    if gross_loss > 0:
        profit_factor = gross_profit / gross_loss
    elif gross_profit > 0:
        profit_factor = float("inf")
    else:
        profit_factor = 0.0
    net_pnl = float(pnls.sum()) if n else 0.0
    avg_win = float(wins.mean()) if n_wins else 0.0
    avg_loss = float((-losses).mean()) if n_losses else 0.0
    expectancy = net_pnl / n if n else 0.0
    avg_r = float(r_multiples.mean()) if n else 0.0

    # ---- drawdown on the bar-by-bar equity curve (prepend starting equity)
    eq = np.concatenate([[initial], curve.astype(float)])
    peaks = np.maximum.accumulate(eq)
    drawdowns_abs = eq - peaks
    denom = np.where(peaks > 0, peaks, np.nan)
    drawdowns_pct = np.where(np.isfinite(denom), drawdowns_abs / denom, 0.0)
    max_drawdown_abs = float(-np.min(drawdowns_abs)) if drawdowns_abs.size else 0.0
    max_drawdown_pct = float(np.min(drawdowns_pct) * 100.0) if drawdowns_pct.size else 0.0
    if max_drawdown_pct > 0:
        max_drawdown_pct = 0.0  # numerical guard

    # ---- risk-adjusted ratios from per-bar returns
    returns = np.diff(eq) / np.where(eq[:-1] != 0, eq[:-1], np.nan)
    returns = returns[np.isfinite(returns)]
    ann = annualization_periods(freq)
    sharpe = 0.0
    sortino = 0.0
    if returns.size >= 2 and ann > 0:
        mean_ret = float(np.mean(returns))
        std_ret = float(np.std(returns, ddof=1))
        if std_ret > 0:
            sharpe = mean_ret / std_ret * math.sqrt(ann)
        downside = np.minimum(returns, 0.0)
        downside_dev = float(np.sqrt(np.mean(downside**2)))
        if downside_dev > 0:
            sortino = mean_ret / downside_dev * math.sqrt(ann)

    final_equity = float(curve[-1]) if curve.size else float(initial + net_pnl)
    net_pnl_pct = safe_div(final_equity - initial, initial, 0.0) * 100.0
    calmar = net_pnl_pct / abs(max_drawdown_pct) if max_drawdown_pct < 0 else 0.0
    recovery_factor = net_pnl / max_drawdown_abs if max_drawdown_abs > 0 else 0.0

    exit_reasons = dict(Counter(str(_get(t, "exit_reason", "unknown")) for t in trade_list))
    exit_reasons = {k: int(v) for k, v in sorted(exit_reasons.items())}

    return {
        "n_trades": int(n),
        "n_wins": int(n_wins),
        "n_losses": int(n_losses),
        "win_rate": float(win_rate),
        "profit_factor": float(profit_factor),
        "net_pnl": float(net_pnl),
        "net_pnl_pct": float(net_pnl_pct),
        "avg_r": float(avg_r),
        "expectancy": float(expectancy),
        "avg_win": float(avg_win),
        "avg_loss": float(avg_loss),
        "gross_profit": float(gross_profit),
        "gross_loss": float(gross_loss),
        "fees_paid": float(fees.sum()) if fees.size else 0.0,
        "max_drawdown_pct": float(max_drawdown_pct),
        "max_drawdown_abs": float(max_drawdown_abs),
        "sharpe": float(sharpe),
        "sortino": float(sortino),
        "calmar": float(calmar),
        "recovery_factor": float(recovery_factor),
        "final_equity": float(final_equity),
        "initial_equity": float(initial),
        "exit_reasons": exit_reasons,
        "avg_bars_held": float(bars_held.mean()) if n else 0.0,
    }


def stats_from_config(
    trades: Optional[Iterable[Any]],
    equity_curve: Optional[Iterable[float] | np.ndarray],
    config: Optional[Config] = None,
) -> Dict[str, Any]:
    cfg = config or Config()
    return compute_stats(trades, equity_curve, cfg.initial_equity, freq=cfg.ltf)


def format_stats_table(stats: Dict[str, Any]) -> Dict[str, str]:
    """Human-friendly formatting used by the CLI and reports."""

    pf = stats.get("profit_factor", 0.0)
    return {
        "Trades": f"{stats.get('n_trades', 0)}",
        "Win rate": f"{stats.get('win_rate', 0.0) * 100:.2f}%",
        "Profit factor": ("∞" if isinstance(pf, float) and math.isinf(pf) else f"{pf:.2f}"),
        "Net PnL": f"{stats.get('net_pnl', 0.0):,.2f} ({stats.get('net_pnl_pct', 0.0):.2f}%)",
        "Avg R": f"{stats.get('avg_r', 0.0):.2f}",
        "Max DD": f"{stats.get('max_drawdown_pct', 0.0):.2f}%",
        "Sharpe": f"{stats.get('sharpe', 0.0):.2f}",
        "Sortino": f"{stats.get('sortino', 0.0):.2f}",
        "Final equity": f"{stats.get('final_equity', 0.0):,.2f}",
        "Exit reasons": str(stats.get("exit_reasons", {})),
    }


__all__ = ["compute_stats", "stats_from_config", "format_stats_table"]
