# Plugins

The core pipeline is deterministic and intentionally small. Extensions —
custom scorers, indicators and backtest engines — plug in by subclassing the
plugin base classes and registering them either with a decorator or through a
Python entry point.

## 1. Plugin types

| Base class | Purpose | Key method / behaviour |
| --- | --- | --- |
| `ScorerPlugin(ConfluenceScorer)` | Replace or extend the nine-factor scorer. | `score(features) -> DataFrame` containing factor columns and `score` in `[-1, 1]`; subclass and override `compute_factors` or `score`. |
| `IndicatorPlugin` | Add indicator columns to a feature frame. | `compute(df, config) -> DataFrame` of new columns; `apply(df, config)` merges them into a copy. |
| `BacktestPlugin(Backtest)` | Custom execution/exit logic. | Override `run(...)` while returning the standard `trades` / `equity_curve` keys. |

All plugins inherit `name`, `version`, `description`, optional `__init__(**options)`
and a `plugin_info()` classmethod used by the CLI listing.

Plugins must be pure with respect to time: only the current and earlier rows
may influence a value. A plugin that reads future rows breaks the anti-repaint
guarantee (`ANTI_REPAINT.md`); include a truncation test whenever your plugin
is used to produce signals.

## 2. Registering a plugin

### Decorator (in-process)

```python
from htf_suite.plugins import ScorerPlugin, plugin

@plugin                       # registered as "my_scorer"
class MyScorer(ScorerPlugin):
    name = "my_scorer"
    version = "0.1.0"
    description = "My custom confluence scorer"

    def score(self, features):
        result = super().score(features)
        ...
        return result
```

`@plugin(name="explicit_name")` overrides the registry key.

### Entry point (installable package)

In your package's `pyproject.toml`:

```toml
[project.entry-points."htf.plugins"]
volume_regime = "my_htf_plugin.scorer:VolumeRegimeScorer"
```

The entry point must resolve to a class (or an object exposing a `.plugin`
class). Entry points are discovered lazily the first time a plugin is listed
or requested. A failing entry point logs a warning and is skipped, never
fatal.

## 3. Example scorer plugin

```python
# my_htf_plugin/scorer.py
from __future__ import annotations

import numpy as np
import pandas as pd

from htf_suite.plugins import ScorerPlugin


class VolumeRegimeScorer(ScorerPlugin):
    """Dampen the canonical score when volume dries up.

    All operations are trailing: the 20-bar mean uses only past/current volume.
    """

    name = "volume_regime"
    version = "0.1.0"
    description = "Canonical confluence scaled by a volume-expansion regime"

    def score(self, features: pd.DataFrame) -> pd.DataFrame:
        result = super().score(features)          # factor columns + "score"
        volume = pd.to_numeric(features["volume"], errors="coerce").fillna(0.0)
        baseline = volume.rolling(20, min_periods=5).mean()
        ratio = (volume / baseline.replace(0.0, np.nan)).fillna(0.0)

        # 0.7x in quiet tape, up to 1.0x when volume expands; never amplifies.
        multiplier = 0.7 + 0.3 * np.tanh(np.maximum(ratio - 1.0, 0.0))
        base = result["score"].to_numpy(dtype=float)
        result["score"] = np.clip(base * multiplier.to_numpy(), -1.0, 1.0)
        return result
```

Use it directly with the pipeline:

```python
from htf_suite.config import Config
from htf_suite.data import DataLoader
from htf_suite.pipeline import run_pipeline
from my_htf_plugin.scorer import VolumeRegimeScorer

df = DataLoader.synthetic(n=2000, seed=42)
cfg = Config(ltf="15min", htf="4h", confluence_threshold=0.55, seed=42)
result = run_pipeline(df, cfg, scorer=VolumeRegimeScorer(cfg))
print(result["summary"]["n_signals"], result["stats"]["net_pnl"])
```

Or resolve it from the registry:

```python
from htf_suite.plugins import get_plugin
from htf_suite.plugins.base import ScorerPlugin

scorer_cls = get_plugin("volume_regime")
assert issubclass(scorer_cls, ScorerPlugin)
result = run_pipeline(df, cfg, scorer=scorer_cls(cfg))
```

## 4. Inspecting installed plugins

```bash
htf plugins
```

The Rich table lists `name`, `kind` (base class), `version` and
`description`. An empty registry prints a hint about `@plugin`. In Python:

```python
from htf_suite.plugins import list_plugins, load_plugins

loaded = load_plugins()       # returns number of newly discovered entry points
for info in list_plugins():
    print(info["name"], info["kind"], info.get("version", ""))
```

## 5. Example indicator plugin

```python
import pandas as pd
from htf_suite.plugins import IndicatorPlugin


class SessionVwap(IndicatorPlugin):
    name = "session_vwap"
    version = "0.1.0"
    description = "UTC-day anchored VWAP"

    def compute(self, df: pd.DataFrame, config) -> pd.Series:
        typical = (df["high"] + df["low"] + df["close"]) / 3.0
        session = df.index.floor("D")
        pv = (typical * df["volume"]).groupby(session).cumsum()
        vol = df["volume"].groupby(session).cumsum().replace(0.0, float("nan"))
        return (pv / vol).rename("vwap_session")
```

`SessionVwap().apply(df, cfg)` returns a copy of `df` with a
`vwap_session` column. Indicator output is aligned by index; existing OHLCV or
HTF columns should not be overwritten.

## 6. Causality test for a scorer

```python
import pandas as pd
from htf_suite.config import Config
from htf_suite.data import DataLoader
from htf_suite.pipeline import run_pipeline
from my_htf_plugin.scorer import VolumeRegimeScorer


def test_scorer_is_causal():
    df = DataLoader.synthetic(n=1200, seed=42)
    cfg = Config(ltf="15min", htf="4h", seed=42)

    full = run_pipeline(df, cfg, scorer=VolumeRegimeScorer(cfg), include_backtest=False)
    cut = run_pipeline(df.iloc[:900].copy(), cfg, scorer=VolumeRegimeScorer(cfg), include_backtest=False)

    a = full["df_signals"]["score"].iloc[:900].reset_index(drop=True)
    b = cut["df_signals"]["score"].iloc[:900].reset_index(drop=True)
    pd.testing.assert_series_equal(a, b)

    shocked = df.copy()
    shocked.iloc[900:, shocked.columns.get_loc("close")] *= 5.0
    after = run_pipeline(shocked, cfg, scorer=VolumeRegimeScorer(cfg), include_backtest=False)
    c = after["df_signals"]["score"].iloc[:900].reset_index(drop=True)
    pd.testing.assert_series_equal(a, c)
```

If the comparison fails, search for `shift(-k)`, centred rolling windows, or
full-series statistics (mean/std/max over the whole column) instead of
trailing rolling values.

## 7. Design guidelines

* **Stay in range.** Score columns must lie in `[-1, 1]`; signal generation and
  risk sizing assume it.
* **Return the full frame.** A `ScorerPlugin.score` override should return all
  canonical factor columns plus `score` (calling `super().score` guarantees it).
* **Handle NaNs explicitly** with `fillna(0.0)`; never pass NaN scores into the
  backtester.
* **Be deterministic.** No randomness, wall-clock values or network calls in
  scoring paths.
* **Keep it fast.** Prefer vectorised pandas/NumPy over row-wise Python loops.

## 8. Uninstall cleanly

```bash
pip uninstall my-htf-plugin
htf plugins    # entry point disappears; core requires no changes
```
