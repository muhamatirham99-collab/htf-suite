"""Configuration model for HTF Trading Suite.

All thresholds are expressed as fractions (``0.01`` == 1 %) unless the field
name explicitly ends in ``_pct`` for a percentage-of-price distance.
"""

from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path
from typing import Any, Dict, Mapping, Optional

import yaml

DEFAULT_FACTOR_WEIGHTS: Dict[str, float] = {
    "htf_trend": 1.5,
    "htf_candle": 1.0,
    "range_position": 1.0,
    "liquidity_sweep": 1.0,
    "fvg": 1.2,
    "order_block": 1.2,
    "structure": 1.3,
    "momentum": 0.8,
    "volume": 0.6,
}

FACTOR_NAMES = tuple(DEFAULT_FACTOR_WEIGHTS.keys())

# DataFrame column names holding each raw factor. Only ``volume`` collides
# with the OHLCV column, so that one gets a suffix; Signal.factors always uses
# the canonical factor names.
FACTOR_COLUMNS: Dict[str, str] = {
    name: ("volume_factor" if name == "volume" else name) for name in FACTOR_NAMES
}


def factor_column(name: str) -> str:
    """Return the DataFrame column that stores raw factor ``name``."""

    if name not in DEFAULT_FACTOR_WEIGHTS:
        raise KeyError(f"unknown factor: {name!r}")
    return FACTOR_COLUMNS[name]


_TF_UNITS = {
    "m": ("min", 60.0),
    "min": ("min", 60.0),
    "t": ("min", 60.0),
    "h": ("h", 3600.0),
    "d": ("D", 86400.0),
    "w": ("W", 7 * 86400.0),
}

_MONTH_SECONDS = 30 * 86400.0


def parse_timeframe(tf: str) -> tuple[str, float]:
    """Return ``(pandas_rule, seconds)`` for a human timeframe string.

    Supported aliases: ``1m``, ``15m``, ``1h``, ``4h``, ``1d``, ``1w`` and
    ``1MS`` (calendar month, approximated as 30 days for ordering checks).
    """

    if not isinstance(tf, str) or not tf.strip():
        raise ValueError("timeframe must be a non-empty string such as '15min' or '4h'")
    raw = tf.strip()
    low = raw.lower()
    if low in {"1mo", "1month", "1ms", "ms", "monthly"}:
        return "MS", _MONTH_SECONDS

    # pandas style: 15min, 4h, 1D, 1W, 5T ...
    import re

    m = re.fullmatch(r"(\d+)\s*([a-zA-Z]+)", raw)
    if not m:
        raise ValueError(f"unsupported timeframe: {tf!r}")
    amount = int(m.group(1))
    if amount <= 0:
        raise ValueError(f"timeframe amount must be positive: {tf!r}")
    unit_raw = m.group(2)
    unit = unit_raw.lower()
    aliases = {"mins": "min", "minute": "min", "minutes": "min", "hours": "h", "hour": "h",
               "days": "d", "day": "d", "weeks": "w", "week": "w", "wk": "w"}
    unit = aliases.get(unit, unit)
    if unit not in _TF_UNITS:
        raise ValueError(f"unsupported timeframe unit in {tf!r}")
    suffix, seconds = _TF_UNITS[unit]
    rule = f"{amount}{suffix}"
    if suffix in {"min", "h"}:
        # pandas prefers lowercase 'min'/'h'; both are accepted by pandas 2/3
        pass
    return rule, amount * seconds


def align_timestamp_to_timeframe(ts, timeframe: str):
    """Floor a timestamp to the start of its candle for a timeframe."""

    import pandas as pd

    rule, _ = parse_timeframe(timeframe)
    if rule == "MS":
        return pd.Timestamp(ts).floor("D").replace(day=1)
    return pd.Timestamp(ts).floor(rule)


@dataclass
class Config:
    """Everything that controls the deterministic HTF analysis pipeline."""

    # Timeframes
    ltf: str = "15min"
    htf: str = "4h"

    # Swing detection
    swing_lookback: int = 5
    swing_max_age: int = 500

    # Order blocks
    ob_lookback: int = 10
    ob_require_break: bool = True
    ob_max_age: int = 300

    # Fair value gaps
    fvg_min_size_pct: float = 0.05
    fvg_max_age: int = 200

    # Liquidity
    liquidity_tolerance_pct: float = 0.10
    liquidity_min_touches: int = 2
    sweep_lookback: int = 30

    # Dealing range
    dealing_range_lookback: int = 80

    # Confluence
    confluence_threshold: float = 0.55
    factor_weights: Dict[str, float] = field(
        default_factory=lambda: dict(DEFAULT_FACTOR_WEIGHTS)
    )

    # ATR / risk
    atr_period: int = 14
    stop_atr_mult: float = 1.5
    target_r_mult: float = 2.0
    max_bars_in_trade: int = 40

    # Signal generation
    cooldown_bars: int = 5

    # Backtest
    initial_equity: float = 10_000.0
    risk_per_trade: float = 0.01
    fee_pct: float = 0.0004
    slippage_pct: float = 0.0002

    # Runtime
    seed: int = 42
    verbose: bool = True
    use_rust: bool = True
    use_cpp: bool = True

    def __post_init__(self) -> None:
        self.validate()

    # ------------------------------------------------------------------ validation
    def validate(self) -> "Config":
        _, ltf_sec = parse_timeframe(self.ltf)
        _, htf_sec = parse_timeframe(self.htf)
        if ltf_sec >= htf_sec:
            raise ValueError("ltf must be lower than htf")

        def positive(name: str, allow_zero: bool = False) -> None:
            value = getattr(self, name)
            if value is None or value < 0 or (value == 0 and not allow_zero):
                qualifier = "non-negative" if allow_zero else "positive"
                raise ValueError(f"{name} must be {qualifier} (got {value!r})")

        for name in ("atr_period", "stop_atr_mult", "target_r_mult", "max_bars_in_trade",
                     "initial_equity", "risk_per_trade", "swing_lookback", "dealing_range_lookback"):
            positive(name)
        for name in ("swing_max_age", "ob_lookback", "ob_max_age", "fvg_min_size_pct",
                     "fvg_max_age", "liquidity_tolerance_pct", "sweep_lookback", "cooldown_bars",
                     "fee_pct", "slippage_pct"):
            positive(name, allow_zero=True)
        if int(self.liquidity_min_touches) < 2:
            raise ValueError("liquidity_min_touches must be at least 2")
        if not 0.0 <= float(self.confluence_threshold) <= 1.0:
            raise ValueError("confluence_threshold must be between 0 and 1")
        if not 0.0 < float(self.risk_per_trade) <= 1.0:
            raise ValueError("risk_per_trade must be in (0, 1] (fraction of equity)")
        if int(self.atr_period) != self.atr_period:
            raise ValueError("atr_period must be an integer")

        if not isinstance(self.factor_weights, Mapping) or not self.factor_weights:
            raise ValueError("factor_weights must be a non-empty mapping")
        unknown = set(self.factor_weights) - set(DEFAULT_FACTOR_WEIGHTS)
        if unknown:
            raise ValueError(f"unknown factor weight(s): {sorted(unknown)}")
        missing = set(DEFAULT_FACTOR_WEIGHTS) - set(self.factor_weights)
        if missing:
            raise ValueError(f"missing factor weight(s): {sorted(missing)}")
        for key, value in self.factor_weights.items():
            if float(value) < 0:
                raise ValueError(f"factor weight {key!r} must be non-negative")
        if sum(float(v) for v in self.factor_weights.values()) <= 0:
            raise ValueError("sum of factor weights must be positive")
        self.factor_weights = {k: float(v) for k, v in self.factor_weights.items()}
        return self

    # ------------------------------------------------------------------ factories
    @classmethod
    def from_dict(cls, data: Optional[Mapping[str, Any]] = None, *, strict: bool = False) -> "Config":
        data = dict(data or {})
        aliases = {
            "confluence": "confluence_threshold",
            "threshold": "confluence_threshold",
            "weights": "factor_weights",
        }
        for src, dst in aliases.items():
            if src in data and dst not in data:
                data[dst] = data.pop(src)
        valid = {f.name for f in fields(cls)}
        unknown = set(data) - valid
        if strict and unknown:
            raise ValueError(f"unknown config field(s): {sorted(unknown)}")
        kwargs = {k: v for k, v in data.items() if k in valid}
        if "factor_weights" in kwargs and kwargs["factor_weights"] is not None:
            merged = dict(DEFAULT_FACTOR_WEIGHTS)
            merged.update({str(k): float(v) for k, v in dict(kwargs["factor_weights"]).items()})
            kwargs["factor_weights"] = merged
        # Coerce numeric strings (useful for env / YAML edge cases).
        for name in ("swing_lookback", "swing_max_age", "ob_lookback", "ob_max_age", "fvg_max_age",
                     "liquidity_min_touches", "sweep_lookback", "dealing_range_lookback",
                     "atr_period", "max_bars_in_trade", "cooldown_bars", "seed"):
            if name in kwargs and kwargs[name] is not None:
                kwargs[name] = int(kwargs[name])
        for name in ("fvg_min_size_pct", "liquidity_tolerance_pct", "confluence_threshold",
                     "stop_atr_mult", "target_r_mult", "initial_equity", "risk_per_trade",
                     "fee_pct", "slippage_pct"):
            if name in kwargs and kwargs[name] is not None:
                kwargs[name] = float(kwargs[name])
        return cls(**kwargs)

    @classmethod
    def from_file(cls, path: str | os.PathLike[str]) -> "Config":
        p = Path(path)
        if not p.exists():
            raise FileNotFoundError(f"config file not found: {p}")
        text = p.read_text(encoding="utf-8")
        if p.suffix.lower() == ".json":
            data = json.loads(text)
        else:
            data = yaml.safe_load(text) or {}
        if not isinstance(data, Mapping):
            raise ValueError("config file must contain a mapping at the top level")
        # Allow a nested `config:` block, e.g. an API-style YAML file.
        if "config" in data and isinstance(data["config"], Mapping):
            data = data["config"]
        return cls.from_dict(data)

    @classmethod
    def from_env(cls, prefix: str = "HTF_", base: Optional["Config"] = None) -> "Config":
        """Overlay ``HTF_<FIELD>`` environment variables on a config."""

        data = base.to_dict() if base is not None else {}
        for f in fields(cls):
            key = f"{prefix}{f.name.upper()}"
            if key not in os.environ:
                continue
            raw = os.environ[key]
            if f.name == "factor_weights":
                data[f.name] = json.loads(raw)
            elif f.name in {"ob_require_break", "verbose", "use_rust", "use_cpp"}:
                data[f.name] = raw.strip().lower() in {"1", "true", "yes", "on"}
            elif f.name in {"ltf", "htf"}:
                data[f.name] = raw
            else:
                # yaml.safe_load parses numbers cleanly ("0.6" -> 0.6).
                data[f.name] = yaml.safe_load(raw)
        return cls.from_dict(data)

    def to_dict(self) -> Dict[str, Any]:
        out = asdict(self)
        out["factor_weights"] = dict(self.factor_weights)
        return out

    def to_json(self, indent: int = 2) -> str:
        return json.dumps(self.to_dict(), indent=indent, sort_keys=False)

    def replace(self, **changes: Any) -> "Config":
        data = self.to_dict()
        data.update(changes)
        return Config.from_dict(data)


def load_config(
    path: Optional[str | os.PathLike[str]] = None,
    overrides: Optional[Mapping[str, Any]] = None,
    *,
    use_env: bool = True,
) -> Config:
    """Build a config from an optional file, then env vars, then explicit overrides."""

    base = Config.from_file(path) if path else Config()
    if use_env:
        base = Config.from_env(base=base)
    if overrides:
        data = base.to_dict()
        clean = {k: v for k, v in overrides.items() if v is not None}
        data.update(clean)
        base = Config.from_dict(data)
    return base
