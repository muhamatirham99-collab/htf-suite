"""HTF Trading Suite — Multi-Language Edition.

Python reference engine for anti-repaint higher-timeframe confluence analysis,
signal generation, ATR backtesting and reporting.

Quickstart::

    from htf_suite import Config, DataLoader, run_pipeline

    df = DataLoader.synthetic(n=4000, seed=42)
    result = run_pipeline(df, Config(ltf="15min", htf="4h"))
    print(result["summary"], result["stats"]["win_rate"])
"""

from .backtest import Backtest, run_backtest
from .config import (
    DEFAULT_FACTOR_WEIGHTS,
    FACTOR_COLUMNS,
    FACTOR_NAMES,
    Config,
    factor_column,
    load_config,
    parse_timeframe,
)
from .confluence import ConfluenceScorer
from .data import DataLoader, DataValidationError
from .exporter import (
    build_report,
    export_bundle,
    write_bibtex,
    write_equity_csv,
    write_report,
    write_signals_csv,
    write_trades_csv,
)
from .fvg import detect_fvg
from .fvg import detect_fvg as find_fvgs
from .grid import expand_grid, grid_search
from .htf import compute_htf, merge_htf, prepare_htf, resample_ohlcv
from .liquidity import cluster_liquidity, detect_sweeps
from .metrics import compute_stats
from .order_blocks import detect_order_blocks
from .pipeline import build_payload, run_pipeline
from .premium_discount import dealing_range_features, latest_dealing_range
from .signals import SignalGenerator, generate_signals, score_features
from .structure import detect_structure
from .swings import detect_swings
from .types import (
    DealingRange,
    FVG,
    LiquidityLevel,
    OrderBlock,
    Signal,
    StructureEvent,
    Sweep,
    Swing,
    Trade,
)
from .version import VERSION_TUPLE, __version__

__all__ = [
    "__version__",
    "VERSION_TUPLE",
    "Config",
    "DEFAULT_FACTOR_WEIGHTS",
    "FACTOR_COLUMNS",
    "FACTOR_NAMES",
    "factor_column",
    "load_config",
    "parse_timeframe",
    "DataLoader",
    "DataValidationError",
    "ConfluenceScorer",
    "SignalGenerator",
    "generate_signals",
    "score_features",
    "Backtest",
    "run_backtest",
    "run_pipeline",
    "build_payload",
    "compute_stats",
    "detect_swings",
    "detect_structure",
    "detect_order_blocks",
    "detect_fvg",
    "find_fvgs",
    "cluster_liquidity",
    "detect_sweeps",
    "dealing_range_features",
    "latest_dealing_range",
    "compute_htf",
    "merge_htf",
    "prepare_htf",
    "resample_ohlcv",
    "grid_search",
    "expand_grid",
    "build_report",
    "write_report",
    "write_bibtex",
    "write_equity_csv",
    "write_signals_csv",
    "write_trades_csv",
    "export_bundle",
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
