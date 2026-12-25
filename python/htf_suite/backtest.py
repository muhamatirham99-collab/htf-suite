"""Event-driven backtest engine: next-open entries, ATR stops, R targets."""

from __future__ import annotations

from typing import Any, Dict, List, Optional

import numpy as np
import pandas as pd

from .config import Config
from .types import Signal, Trade


class Backtest:
    """Deterministic single-position backtester.

    Execution rules
    ---------------
    * A signal on bar ``i`` is filled at the **open of bar ``i + 1``** with slippage.
    * Stop distance = ``stop_atr_mult * ATR`` at the signal bar; target =
      ``target_r_mult * stop distance`` from entry.
    * Size risks ``risk_per_trade * equity`` between entry and stop.
    * Fees are charged on entry and exit notional; slippage is applied on both fills.
    * If stop and target are both inside one bar, the stop is assumed first.
    * Exit reasons: ``stop``, ``target``, ``timeout`` (``max_bars_in_trade``),
      ``signal_flip`` (opposite signal closes and reverses at next open), ``eod``.
    """

    def __init__(self, config: Optional[Config] = None) -> None:
        self.config = config or Config()

    # ------------------------------------------------------------------ helpers
    @staticmethod
    def _signal_array(df: pd.DataFrame, signals: Optional[List[Signal]]) -> np.ndarray:
        n = len(df)
        if signals is not None:
            arr = np.zeros(n, dtype=int)
            for signal in signals:
                if 0 <= int(signal.index) < n:
                    arr[int(signal.index)] = 1 if signal.direction == "long" else -1
            return arr
        if "long_signal" in df.columns or "short_signal" in df.columns:
            longs = df["long_signal"].fillna(False).astype(bool).to_numpy() if "long_signal" in df.columns else np.zeros(n, bool)
            shorts = df["short_signal"].fillna(False).astype(bool).to_numpy() if "short_signal" in df.columns else np.zeros(n, bool)
            return longs.astype(int) - shorts.astype(int)
        if "signal" in df.columns:
            labels = df["signal"].fillna("").astype(str).str.lower()
            return np.where(labels == "long", 1, np.where(labels == "short", -1, 0)).astype(int)
        raise ValueError("no signals found: pass signals= or provide long_signal/short_signal/signal columns")

    def _close_position(
        self,
        pos: Dict[str, Any],
        exit_index: int,
        raw_exit_price: float,
        exit_reason: str,
        timestamps: pd.Series,
    ) -> tuple[Trade, float]:
        cfg = self.config
        direction = int(pos["direction"])
        entry_price = float(pos["entry_price"])
        # Exit slippage always works against the position.
        slippage = cfg.slippage_pct
        if direction > 0:
            exit_price = float(raw_exit_price) * (1.0 - slippage)
        else:
            exit_price = float(raw_exit_price) * (1.0 + slippage)
        size = float(pos["size"])
        entry_fee = entry_price * size * cfg.fee_pct
        exit_fee = exit_price * size * cfg.fee_pct
        fees = entry_fee + exit_fee
        gross = (exit_price - entry_price) * size * direction
        pnl = gross - fees
        notional = max(entry_price * size, 1e-12)
        risk_amount = max(float(pos["risk_amount"]), 1e-12)
        bars_held = int(exit_index - int(pos["entry_index"]))
        trade = Trade(
            entry_index=int(pos["entry_index"]),
            exit_index=int(exit_index),
            direction="long" if direction > 0 else "short",
            entry_time=pd.Timestamp(timestamps.iloc[pos["entry_index"]]),
            exit_time=pd.Timestamp(timestamps.iloc[exit_index]),
            entry_price=float(entry_price),
            exit_price=float(exit_price),
            stop=float(pos["stop"]),
            target=float(pos["target"]),
            pnl=float(pnl),
            pnl_pct=float(pnl / notional),
            r_multiple=float(pnl / risk_amount),
            exit_reason=exit_reason,
            bars_held=bars_held,
            size=float(size),
            fees=float(fees),
        )
        return trade, float(pnl)

    # ------------------------------------------------------------------ engine
    def run(self, df: pd.DataFrame, signals: Optional[List[Signal]] = None) -> Dict[str, Any]:
        cfg = self.config
        n = len(df)
        result: Dict[str, Any] = {
            "trades": [],
            "equity_curve": np.full(n, float(cfg.initial_equity), dtype=float),
            "equity_timestamps": pd.to_datetime(df["timestamp"], utc=True) if n else pd.Series(dtype="datetime64[ns, UTC]"),
            "initial_equity": float(cfg.initial_equity),
            "final_equity": float(cfg.initial_equity),
            "signals_used": 0,
        }
        if n == 0:
            return result

        sig = self._signal_array(df, signals)
        result["signals_used"] = int(np.count_nonzero(sig))
        open_ = df["open"].to_numpy(dtype=np.float64)
        high = df["high"].to_numpy(dtype=np.float64)
        low = df["low"].to_numpy(dtype=np.float64)
        close = df["close"].to_numpy(dtype=np.float64)
        if "atr" in df.columns:
            atr_values = pd.to_numeric(df["atr"], errors="coerce").to_numpy(dtype=np.float64)
        else:
            atr_values = np.full(n, np.nan)

        timestamps = pd.to_datetime(df["timestamp"], utc=True).reset_index(drop=True)
        equity = float(cfg.initial_equity)
        equity_curve = np.full(n, equity, dtype=float)
        trades: List[Trade] = []
        position: Optional[Dict[str, Any]] = None
        pending_exit = False

        def open_position(signal_index: int, fill_index: int) -> Optional[Dict[str, Any]]:
            if equity <= 0 or not np.isfinite(atr_values[signal_index]) or atr_values[signal_index] <= 0:
                return None
            direction = int(sig[signal_index])
            if direction == 0:
                return None
            stop_distance = float(cfg.stop_atr_mult * atr_values[signal_index])
            if not np.isfinite(stop_distance) or stop_distance <= 0:
                return None
            raw_open = float(open_[fill_index])
            if direction > 0:
                entry_price = raw_open * (1.0 + cfg.slippage_pct)
                stop = entry_price - stop_distance
                target = entry_price + cfg.target_r_mult * stop_distance
            else:
                entry_price = raw_open * (1.0 - cfg.slippage_pct)
                stop = entry_price + stop_distance
                target = entry_price - cfg.target_r_mult * stop_distance
            if entry_price <= 0 or stop <= 0:
                return None
            risk_amount = equity * cfg.risk_per_trade
            size = risk_amount / stop_distance
            if not np.isfinite(size) or size <= 0:
                return None
            return {
                "direction": direction,
                "entry_index": int(fill_index),
                "entry_price": float(entry_price),
                "stop": float(stop),
                "target": float(target),
                "size": float(size),
                "risk_amount": float(risk_amount),
                "equity_at_entry": float(equity),
            }

        def evaluate_intrabar(pos: Dict[str, Any], i: int) -> Optional[tuple[float, str]]:
            direction = int(pos["direction"])
            stop = float(pos["stop"])
            target = float(pos["target"])
            bar_open, bar_high, bar_low, bar_close = float(open_[i]), float(high[i]), float(low[i]), float(close[i])
            # Gap through stop/target at the open (only possible after entry bar).
            if i > int(pos["entry_index"]):
                if direction > 0:
                    if bar_open <= stop:
                        return bar_open, "stop"
                    if bar_open >= target:
                        return bar_open, "target"
                else:
                    if bar_open >= stop:
                        return bar_open, "stop"
                    if bar_open <= target:
                        return bar_open, "target"
            if direction > 0:
                hit_stop = bar_low <= stop
                hit_target = bar_high >= target
                if hit_stop:  # conservative: stop first when both are touched
                    return stop, "stop"
                if hit_target:
                    return target, "target"
            else:
                hit_stop = bar_high >= stop
                hit_target = bar_low <= target
                if hit_stop:
                    return stop, "stop"
                if hit_target:
                    return target, "target"
            if int(i - int(pos["entry_index"])) >= int(cfg.max_bars_in_trade):
                return bar_close, "timeout"
            return None

        for i in range(n):
            # 1) At the open: close a pending signal-flip position.
            if position is not None and pending_exit:
                trade, pnl = self._close_position(position, i, float(open_[i]), "signal_flip", timestamps)
                trades.append(trade)
                equity += pnl
                position = None
                pending_exit = False
                if equity <= 0:
                    # Ruined: no further entries.
                    equity_curve[i] = max(equity, 0.0)
                    continue

            # 2) At the open: enter on the previous bar's signal.
            if position is None and i >= 1 and sig[i - 1] != 0:
                position = open_position(i - 1, i)

            # 3) Intrabar risk management on this bar.
            if position is not None:
                exit_hit = evaluate_intrabar(position, i)
                if exit_hit is not None:
                    raw_exit, reason = exit_hit
                    if i == n - 1 and reason == "timeout":
                        # Timeout and end-of-data coincide; timeout label is more informative.
                        pass
                    trade, pnl = self._close_position(position, i, raw_exit, reason, timestamps)
                    trades.append(trade)
                    equity += pnl
                    position = None
                elif i == n - 1:
                    trade, pnl = self._close_position(position, i, float(close[i]), "eod", timestamps)
                    trades.append(trade)
                    equity += pnl
                    position = None
                elif sig[i] == -int(position["direction"]):
                    # Opposite signal at this close -> exit (and reverse) at next open.
                    pending_exit = True

            # 4) Mark-to-market equity at the close.
            if position is not None:
                direction = int(position["direction"])
                unrealized = (float(close[i]) - float(position["entry_price"])) * float(position["size"]) * direction
                equity_curve[i] = equity + unrealized
            else:
                equity_curve[i] = equity

        # Safety net: any leftover exposure is closed at the final close.
        if position is not None:
            last = n - 1
            trade, pnl = self._close_position(position, last, float(close[last]), "eod", timestamps)
            trades.append(trade)
            equity += pnl
            equity_curve[last] = equity

        trades.sort(key=lambda t: (t.entry_index, t.exit_index))
        result["trades"] = trades
        result["equity_curve"] = equity_curve
        result["final_equity"] = float(equity)
        return result


def run_backtest(
    df: pd.DataFrame,
    config: Optional[Config] = None,
    signals: Optional[List[Signal]] = None,
) -> Dict[str, Any]:
    return Backtest(config).run(df, signals=signals)


__all__ = ["Backtest", "run_backtest"]
