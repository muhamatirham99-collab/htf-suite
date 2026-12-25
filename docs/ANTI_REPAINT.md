# The Anti-Repaint Guarantee

Repainting is the most common and most expensive bug in multi-timeframe
strategy code. This document states the rule, the implementation, the proof
obligations and how to audit a change.

## 1. The failure mode

A 15-minute bar closes at 12:15. The 4-hour HTF candle covering 12:00–16:00
closes at 16:00. A naive merge on the HTF candle's **open** timestamp makes the
16:00 close visible at 12:00–12:15. A backtest then "knows" the HTF close four
hours early: it buys or sells before the move and reports returns that cannot
be reproduced live.

Even merging on the HTF bar's own timestamp can leak if the resample labels the
bar at its open rather than its close, or if labels are shifted after the join.

## 2. The rule

> For every LTF bar with timestamp `t`, only HTF candles whose
> `available_at <= t` may be visible, where
> `available_at = htf_bucket_open + htf_interval`.

Consequences:

* At 12:15 with a 4h HTF, the most recent usable HTF candle is the one covering
  08:00–12:00 (`available_at = 12:00`). The 12:00–16:00 candle becomes visible
  at 16:00.
* `htf_trend` (close vs EMA20) and `htf_candle` (close vs open) on an LTF bar
  never change afterwards.
* Deleting the future cannot change the past.

## 3. Implementation

`python/htf_suite/htf.py` performs three steps:

1. **Resample** LTF OHLCV to the HTF interval using left-closed, left-labelled
   buckets with explicit aggregation (open first, high max, low min, close
   last, volume sum).
2. **Shift availability**: `available_at = timestamp + htf_interval` stored as
   a new column.
3. **Point-in-time join**: `pd.merge_asof(ltf, htf, left_on="timestamp",
   right_on="available_at", direction="backward")`.

Because `direction="backward"` picks the latest HTF row whose `available_at`
is `<=` the LTF timestamp, each LTF bar sees exactly the HTF candles that had
actually closed. No future row can match.

All downstream feature builders (swings, structure, order blocks, FVGs,
liquidity, sweeps, dealing range, factors, signals) process rows in ascending
time order and use only current/past values.

## 4. Proof obligations

The guarantee is enforced by tests in `python/tests/test_anti_repaint.py`
(and related suites):

| Test (`test_anti_repaint.py`) | What it proves |
| --- | --- |
| `test_prd_acceptance_anti_repaint_long_signal` | PRD acceptance scenario: a long signal produced with future bars present is identical when only the prefix is supplied. |
| `test_anti_repaint_all_tracked_columns` | For multiple cut points, every tracked feature column (`htf_*`, factors, swings, zones) matches between the full run and the truncated run on the common prefix. |
| `test_anti_repaint_signals_prefix` | Signals on the truncated run equal the full-run signals for the same indices (direction, score, factors). |
| `test_anti_repaint_detected_structures_do_not_change` | Structure events, order blocks, FVGs, liquidity levels and sweeps on the prefix are unchanged. |
| `test_htf_merge_is_causal_on_merged_frame` | No merged row has `htf_available_at > timestamp`; only completed HTF candles are joined. |
| `test_no_signal_uses_incomplete_htf_candle` | Every signal bar sees populated, already-closed HTF values. |
| `test_changing_future_bars_does_not_change_past_scores` | Strongly perturbing the tail leaves scores and signals on the prefix identical. |
| `test_anti_repaint_helper_true` | `anti_repaint_check(df, cfg, cut_bars=50/17)` returns `True`. |

`python/tests/test_api.py` additionally verifies that `/analyze` returns the
same signals as the direct pipeline for identical inputs. The acceptance
criterion is exact equality of signal index, direction and score (and factor
vector) after the cut. Floating-point operations are performed in the same
order on the same prefixes, so equality is exact rather than approximate.

## 5. Why an HTF candle is "not repainted" when its forming

A live chart naturally redraws the *current* forming HTF candle as new LTF
bars arrive. That is not repainting in the harmful sense: the engine never
consumes that forming candle for a closed LTF bar. The badge "HTF ready" flips
only when `available_at <= timestamp`. When you add a new bar, previously
emitted LTF signals remain byte-identical.

## 6. Auditing checklist for contributors

Before merging any change to `htf.py`, `confluence.py`, `signals.py` or
`pipeline.py`:

- [ ] Does the new feature read any column produced by resampling? If so, is it
      joined through `available_at` with `merge_asof(direction="backward")`?
- [ ] Are rolling windows strictly trailing (no `center=True`, no negative
      shifts, no `.iloc[i + k]` lookahead)?
- [ ] Do truncation tests still pass for several cut points and both timeframes?
- [ ] Are swings only confirmed after `swing_lookback` bars?
- [ ] Do order blocks require the confirming break bar, and FVGs use only
      already-closed candles?
- [ ] Did you avoid reusing index-aligned `.shift(-1)` anywhere upstream of
      signals? (Forward shifts are only allowed when computing realised trade
      outcomes after a signal.)
- [ ] Does `python -m pytest -q python/tests` pass?

## 7. Quick local audit

```python
from htf_suite.config import Config
from htf_suite.data import DataLoader
from htf_suite.htf import anti_repaint_check

df = DataLoader.synthetic(n=1200, seed=7)
cfg = Config(ltf="15min", htf="4h", seed=7)
assert anti_repaint_check(df, cfg, cut_bars=50) is True
```

For deeper checks, compare `run_pipeline(df, cfg)` against
`run_pipeline(df.iloc[:800], cfg)` on the common prefix for the tracked
columns and signals; `python/tests/test_anti_repaint.py` contains the complete
parametrised implementation that you can copy into your own test suite.
