# Tutorial 3 — Grid search and parameter selection

**Goal:** run a systematic parameter sweep, read the ranked output, and avoid
the classic overfitting traps.

## 1. What a grid search does

`htf grid` takes a base configuration plus a mapping of *config field → list of
values*, forms the Cartesian product, runs the full pipeline and backtest for
each combination, and ranks the results by a chosen metric. Every other
setting (fees, risk, timeframe) stays fixed, so differences come from the
grid axes only.

Rankable metrics: `avg_r`, `calmar`, `expectancy`, `final_equity`,
`max_drawdown_pct`, `net_pnl`, `net_pnl_pct`, `profit_factor`,
`recovery_factor`, `sharpe`, `sortino`, `win_rate`.

## 2. Quick run

Create `my_grid.yaml`:

```yaml
confluence_threshold: [0.50, 0.55, 0.60, 0.65]
cooldown_bars: [2, 4, 6]
stop_atr_mult: [1.2, 1.5]
```

Run it:

```bash
htf grid --rows 2000 --seed 42 \
  --config examples/configs/conservative.yaml \
  --grid-file my_grid.yaml \
  --metric sharpe --top 10 --out reports/grid
```

Output: a Rich ranking table, `reports/grid/grid_results.json` and
`reports/grid/grid_results.csv`. On the bundled small grid (24 combinations,
2,000 bars, conservative base) the winner is:

```json
{
  "params": {"confluence_threshold": 0.5, "cooldown_bars": 4, "stop_atr_mult": 1.5},
  "score": 17.54,
  "stats": {
    "n_trades": 58, "win_rate": 0.6034, "profit_factor": 2.815,
    "net_pnl": 2896.34, "net_pnl_pct": 28.96, "max_drawdown_pct": -2.19,
    "sharpe": 17.54, "exit_reasons": {"stop": 23, "target": 33, "timeout": 2}
  }
}
```

Inspect the first rows of `grid_results.csv` to see how quickly Sharpe falls
as the threshold rises — flat plateaus are more trustworthy than a lone spike.

## 3. Programmatic use

```python
from htf_suite.config import Config
from htf_suite.data import DataLoader
from htf_suite.grid import grid_search

df = DataLoader.synthetic(n=2000, seed=42)
base = Config(ltf="15min", htf="4h", confluence_threshold=0.55, cooldown_bars=5, seed=42)
result = grid_search(
    df,
    base,
    {"confluence_threshold": [0.5, 0.55, 0.6], "stop_atr_mult": [1.2, 1.5, 2.0]},
    metric="sharpe",
    symbol="SYNTH",
)
print(result["best"]["params"], round(result["best"]["score"], 3))
print(result["n_combinations"], result["n_completed"])
```

Or through the API:

```bash
curl -s -X POST http://localhost:8000/grid -H 'Content-Type: application/json' -d '{
  "demo": true, "demo_rows": 1000, "metric": "sharpe",
  "grid": {"confluence_threshold": [0.5, 0.55, 0.6], "cooldown_bars": [2, 4]}
}' | python -c "import sys,json; r=json.load(sys.stdin); print(r['best']['params'], r['best']['score'])"
```

## 4. C++ backend

If `htf_grid` is built (`cpp/build/htf_grid`) and discoverable via `PATH` or
`HTF_CPP_BIN`, pass `--backend cpp` (CLI) or `"backend": "cpp"` (API). The
binary receives `{csv_path, base_config, grid, metric}` on stdin and returns
the same result shape (`job_id: "grid_cpp"`, `backend: "cpp"`). The C++ engine
implements the same factor logic approximately; use its ranking to shortlist
candidates, then verify finalists with the Python reference. OpenMP is used
automatically when the binary was built with OpenMP support.

## 5. Choosing a metric

| Goal | Metric | Caution |
| --- | --- | --- |
| Risk-adjusted return | `sharpe` | Sensitive to low trade counts and synthetic smoothness. |
| Drawdown-aware return | `calmar` | Zero/near-zero drawdowns produce extreme values. |
| Consistency per trade | `expectancy` or `avg_r` | Ignores opportunity count. |
| Pure profitability | `net_pnl` / `net_pnl_pct` | Favours high leverage/risk settings. |
| Stability | `profit_factor` | A few large wins can dominate. |

Always read `n_trades`, `max_drawdown_pct` and `exit_reasons` alongside the
ranking metric.

## 6. Avoiding overfitting

1. **Keep the grid small.** 12–48 combinations on a clear hypothesis beat
   thousands of combinations fished for a high score.
2. **Prefer plateaus.** If neighbours `(threshold 0.5, cooldown 4)` and
   `(0.55, 4)` both perform well, the region is robust. A single isolated peak
   usually does not survive new data.
3. **Hold out data.** Tune on 2,000 bars, then run the best candidates on a
   fresh seed or a later date range you did not tune on.
4. **Include costs.** Fix realistic `fee_pct` and `slippage_pct` before
   searching; never tune with zero costs.
5. **Watch trade count.** A Sharpe of 17 on 58 trades is a much weaker claim
   than the same number on 600 trades.
6. **Beware synthetic smoothness.** Demo data is deterministic and has no
   regime shifts, funding or queue effects. Native promotion requires
   walk-forward validation on exchange data.

## 7. Reproducing the bundled example

```bash
python -m htf_suite grid --rows 2000 --seed 42 \
  --config examples/configs/conservative.yaml \
  --grid-file examples/configs/grid_small.yaml \
  --metric sharpe --out examples/grid
```

Compare `examples/grid/grid_results.csv` with your output; the ranking and
scores should match exactly.
