# Tutorial 4 — Writing and registering a plugin

**Goal:** extend the suite with a custom scorer, verify it is causal, and
expose it through the plugin registry and `htf plugins`.

## 1. How scoring works

The engine computes nine signed factor columns in `[-1, 1]`, multiplies them
by `factor_weights`, normalises the weighted sum to `[-1, 1]`, and applies
`confluence_threshold` to produce long/short signals. The provider of those
columns is a `ConfluenceScorer`; a scorer plugin subclasses it through
`ScorerPlugin`.

## 2. Create the package

```text
my-htf-plugin/
├── pyproject.toml
└── my_htf_plugin/
    ├── __init__.py
    └── scorer.py
```

`pyproject.toml`:

```toml
[build-system]
requires = ["setuptools>=68"]
build-backend = "setuptools.build_meta"

[project]
name = "my-htf-plugin"
version = "0.1.0"
dependencies = ["pandas>=2.0", "numpy>=1.24"]

[project.entry-points."htf.plugins"]
volume_regime = "my_htf_plugin.scorer:VolumeRegimeScorer"
```

`my_htf_plugin/scorer.py`:

```python
from __future__ import annotations

import numpy as np
import pandas as pd

from htf_suite.plugins import ScorerPlugin


class VolumeRegimeScorer(ScorerPlugin):
    """Dampen the canonical score when volume dries up."""

    name = "volume_regime"
    version = "0.1.0"
    description = "Canonical confluence scaled by a volume-expansion regime"

    def score(self, features: pd.DataFrame) -> pd.DataFrame:
        # Call the parent to get all nine factor columns plus "score".
        result = super().score(features)
        volume = pd.to_numeric(features["volume"], errors="coerce").fillna(0.0)
        baseline = volume.rolling(20, min_periods=5).mean()   # trailing only
        ratio = (volume / baseline.replace(0.0, np.nan)).fillna(0.0)
        multiplier = 0.7 + 0.3 * np.tanh(np.maximum(ratio - 1.0, 0.0))
        base = result["score"].to_numpy(dtype=float)
        result["score"] = np.clip(base * multiplier.to_numpy(), -1.0, 1.0)
        return result
```

The registry key comes from the class attribute `name` (or an explicit
`@plugin(name="...")` / entry point name when registering directly). Install
the package into the same environment as `htf-suite`:

```bash
pip install -e ./my-htf-plugin
```

## 3. Verify discovery

```bash
htf plugins
```

The Rich table should include `volume_regime` with kind `ScorerPlugin`,
version `0.1.0` and your description. If it is absent, confirm the entry point
group is `htf.plugins` (not `htf_suite.*`) and that the module imports cleanly
in the active interpreter.

## 4. Use the scorer

Using the registry:

```python
from htf_suite.config import Config
from htf_suite.data import DataLoader
from htf_suite.pipeline import run_pipeline
from htf_suite.plugins import get_plugin

df = DataLoader.synthetic(n=2000, seed=42)
cfg = Config(ltf="15min", htf="4h", confluence_threshold=0.55, seed=42)
scorer_cls = get_plugin("volume_regime")      # loads entry points on demand
result = run_pipeline(df, cfg, scorer=scorer_cls(cfg))
print(result["summary"]["n_signals"], result["stats"]["net_pnl"])
```

Or import the class directly (no packaging needed for experiments):

```python
from my_htf_plugin.scorer import VolumeRegimeScorer
result = run_pipeline(df, cfg, scorer=VolumeRegimeScorer(cfg))
```

The pipeline calls `scorer.score(features)`, copies each returned factor
column into the feature frame and derives `score` from the `score` column.
Signal generation, the backtester and exports work unchanged.

## 5. Causality test

Add this test to your plugin package so future edits cannot introduce
look-ahead:

```python
import pandas as pd
from htf_suite.config import Config
from htf_suite.data import DataLoader
from htf_suite.pipeline import run_pipeline
from my_htf_plugin.scorer import VolumeRegimeScorer


def test_scorer_is_causal():
    df = DataLoader.synthetic(n=1200, seed=42)
    cfg = Config(ltf="15min", htf="4h", seed=42)
    make = lambda: VolumeRegimeScorer(cfg)

    full = run_pipeline(df, cfg, scorer=make(), include_backtest=False)
    cut = run_pipeline(df.iloc[:900].copy(), cfg, scorer=make(), include_backtest=False)

    a = full["df_signals"]["score"].iloc[:900].reset_index(drop=True)
    b = cut["df_signals"]["score"].iloc[:900].reset_index(drop=True)
    pd.testing.assert_series_equal(a, b)

    # Changing the future must not move past scores.
    shocked = df.copy()
    shocked.iloc[900:, shocked.columns.get_loc("close")] *= 5.0
    after = run_pipeline(shocked, cfg, scorer=make(), include_backtest=False)
    c = after["df_signals"]["score"].iloc[:900].reset_index(drop=True)
    pd.testing.assert_series_equal(a, c)
```

If the assertion fails, look for negative shifts, centred rolling windows,
whole-series means/stds/maxes, or accidental use of rows after the current
bar.

## 6. Registering without packaging

For notebooks or internal code you can register classes in-process with the
decorator before calling the pipeline:

```python
from htf_suite.plugins import ScorerPlugin, plugin, list_plugins

@plugin(name="volume_regime")
class VolumeRegimeScorer(ScorerPlugin):
    ...

assert any(p["name"] == "volume_regime" for p in list_plugins())
```

## 7. Other plugin types

* **IndicatorPlugin** — implement `compute(df, config)` returning new columns
  (Series or DataFrame aligned to `df.index`), then use `.apply(df, config)`
  to obtain a copy with those columns. Never overwrite OHLCV or HTF columns.
* **BacktestPlugin** — extends `Backtest`; override `run` while returning the
  standard `trades` / `equity_curve` structure. Keep costs, stops, targets and
  timeout semantics consistent with the reference engine.

See [`../PLUGINS.md`](../PLUGINS.md) for the full contract and guidelines.

## 8. Uninstall

```bash
pip uninstall my-htf-plugin
htf plugins    # entry point disappears; no core files were changed
```
