"""Domain objects returned by the HTF Trading Suite engine."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Dict, Optional

import pandas as pd


@dataclass
class Swing:
    index: int
    timestamp: pd.Timestamp
    price: float
    kind: str  # "high" | "low"
    confirmed_at: int

    def to_dict(self) -> Dict[str, Any]:
        return {
            "index": int(self.index),
            "timestamp": pd.Timestamp(self.timestamp).isoformat(),
            "price": float(self.price),
            "kind": self.kind,
            "confirmed_at": int(self.confirmed_at),
        }


@dataclass
class StructureEvent:
    index: int
    timestamp: pd.Timestamp
    kind: str  # "BOS" | "CHoCH"
    direction: str  # "up" | "down"
    broken_level: float
    strength: float

    def to_dict(self) -> Dict[str, Any]:
        return {
            "index": int(self.index),
            "timestamp": pd.Timestamp(self.timestamp).isoformat(),
            "kind": self.kind,
            "direction": self.direction,
            "broken_level": float(self.broken_level),
            "strength": float(self.strength),
        }


@dataclass
class OrderBlock:
    index: int
    timestamp: pd.Timestamp
    direction: str  # "bullish" | "bearish"
    top: float
    bottom: float
    mitigated: bool
    volume: float
    confirmed_at: Optional[int] = None
    mitigated_at: Optional[int] = None

    @property
    def mid(self) -> float:
        return (self.top + self.bottom) / 2.0

    def to_dict(self) -> Dict[str, Any]:
        return {
            "index": int(self.index),
            "timestamp": pd.Timestamp(self.timestamp).isoformat(),
            "direction": self.direction,
            "top": float(self.top),
            "bottom": float(self.bottom),
            "mid": float(self.mid),
            "mitigated": bool(self.mitigated),
            "confirmed_at": self.confirmed_at if self.confirmed_at is not None else int(self.index) + 1,
            "mitigated_at": self.mitigated_at,
            "volume": float(self.volume),
        }


@dataclass
class FVG:
    index: int
    timestamp: pd.Timestamp
    direction: str  # "bullish" | "bearish"
    top: float
    bottom: float
    filled_pct: float
    filled_at: Optional[int] = None
    size_pct: float = 0.0

    @property
    def is_filled(self) -> bool:
        return self.filled_pct >= 0.999999 or self.filled_at is not None

    def to_dict(self) -> Dict[str, Any]:
        return {
            "index": int(self.index),
            "timestamp": pd.Timestamp(self.timestamp).isoformat(),
            "direction": self.direction,
            "top": float(self.top),
            "bottom": float(self.bottom),
            "filled_pct": float(self.filled_pct),
            "filled_at": self.filled_at,
            "size_pct": float(self.size_pct),
        }


@dataclass
class LiquidityLevel:
    price: float
    touches: int
    first_index: int
    last_index: int
    side: str  # "buy" (above price) | "sell" (below price)
    swept: bool = False
    swept_at: Optional[int] = None
    confirmed_at: Optional[int] = None

    def to_dict(self) -> Dict[str, Any]:
        return {
            "price": float(self.price),
            "touches": int(self.touches),
            "first_index": int(self.first_index),
            "last_index": int(self.last_index),
            "side": self.side,
            "swept": bool(self.swept),
            "swept_at": self.swept_at,
            "confirmed_at": self.confirmed_at,
        }


@dataclass
class Sweep:
    index: int
    timestamp: pd.Timestamp
    level: float
    side: str  # "buy" | "sell"
    wick_extreme: float
    close: float
    reclaimed: bool = True

    def to_dict(self) -> Dict[str, Any]:
        return {
            "index": int(self.index),
            "timestamp": pd.Timestamp(self.timestamp).isoformat(),
            "level": float(self.level),
            "side": self.side,
            "wick_extreme": float(self.wick_extreme),
            "close": float(self.close),
            "reclaimed": bool(self.reclaimed),
        }


@dataclass
class DealingRange:
    high: float
    low: float
    equilibrium: float
    position_pct: float
    zone: str  # "premium" | "equilibrium" | "discount"

    def to_dict(self) -> Dict[str, Any]:
        return {
            "high": float(self.high),
            "low": float(self.low),
            "equilibrium": float(self.equilibrium),
            "position_pct": float(self.position_pct),
            "zone": self.zone,
        }


@dataclass
class Signal:
    index: int
    timestamp: pd.Timestamp
    direction: str  # "long" | "short"
    score: float
    factors: Dict[str, float] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "bar_index": int(self.index),
            "timestamp": pd.Timestamp(self.timestamp).isoformat(),
            "direction": self.direction,
            "score": float(self.score),
            "factors": {k: float(v) for k, v in self.factors.items()},
        }


@dataclass
class Trade:
    entry_index: int
    exit_index: int
    direction: str  # "long" | "short"
    entry_time: pd.Timestamp
    exit_time: pd.Timestamp
    entry_price: float
    exit_price: float
    stop: float
    target: float
    pnl: float
    pnl_pct: float
    r_multiple: float
    exit_reason: str  # target | stop | timeout | signal_flip | eod
    bars_held: int
    size: float
    fees: float = 0.0

    def to_dict(self) -> Dict[str, Any]:
        return {
            "entry_index": int(self.entry_index),
            "exit_index": int(self.exit_index),
            "entry_time": pd.Timestamp(self.entry_time).isoformat(),
            "exit_time": pd.Timestamp(self.exit_time).isoformat(),
            "direction": self.direction,
            "entry_price": float(self.entry_price),
            "exit_price": float(self.exit_price),
            "stop": float(self.stop),
            "target": float(self.target),
            "pnl": float(self.pnl),
            "pnl_pct": float(self.pnl_pct),
            "r_multiple": float(self.r_multiple),
            "exit_reason": self.exit_reason,
            "bars_held": int(self.bars_held),
            "size": float(self.size),
            "fees": float(self.fees),
        }


__all__ = [
    "Swing",
    "StructureEvent",
    "OrderBlock",
    "FVG",
    "LiquidityLevel",
    "Sweep",
    "DealingRange",
    "Signal",
    "Trade",
]
