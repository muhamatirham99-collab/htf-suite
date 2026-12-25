# Tutorial 2 — Analysing your own market data

**Goal:** feed a CSV or Parquet OHLCV file into the pipeline, understand the
validation rules, and keep higher-timeframe causality intact.

## 1. Input requirements

| Column | Required | Aliases recognised | Notes |
| --- | --- | --- | --- |
| timestamp | yes | `timestamp`, `time`, `date`, `datetime`, `open_time`, `ts` | ISO-8601, epoch seconds/milliseconds, UTC assumed if naive. |
| open | yes | `open`, `o` | Float. |
| high | yes | `high`, `h` | Must be `>= max(open, close, low)`. |
| low | yes | `low`, `l` | Must be `<= min(open, close, high)`. |
| close | yes | `close`, `c` | Float. |
| volume | no | `volume`, `vol`, `v`, `base_volume`, `quote_volume` | Filled with `0` when absent. |

Rows are sorted by timestamp, duplicate timestamps are dropped (keeping the
last), and numeric strings are coerced to floats. The loader reports remaining
problems with a clear `DataValidationError`.

Recommended LTF frequency: `5min`, `15min` or `1h`; HTF must be strictly
greater (for example `4h` or `1d`). Use a regular bar grid; when in doubt,
resample your data before export.

## 2. Prepare a CSV from Binance klines

```python
# scripts/binance_to_csv.py (example, uses only Python stdlib + requests if installed)
import csv, json, time, urllib.request

def fetch(symbol="BTCUSDT", interval="15m", limit=1000):
    url = f"https://api.binance.com/api/v3/klines?symbol={symbol}&interval={interval}&limit={limit}"
    with urllib.request.urlopen(url, timeout=30) as resp:
        rows = json.load(resp)
    return rows

rows = fetch()
with open("data/BTCUSDT_15m.csv", "w", newline="", encoding="utf-8") as fh:
    writer = csv.writer(fh)
    writer.writerow(["timestamp", "open", "high", "low", "close", "volume"])
    for k in rows:
        # k[0] open time in ms, k[1..5] OHLCV, k[6] close time in ms
        ts = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(k[0] / 1000))
        writer.writerow([ts, k[1], k[2], k[3], k[4], k[5]])
```

Or let the bundled components do it:

```bash
# Go gateway one-shot fetch
cd go && go run . --symbol BTCUSDT --exchange binance --timeframe 15min --limit 1000 > ../data/BTCUSDT_15m.json
# Or use the Python CLI fetch command (writes CSV depending on flags; see --help)
htf fetch --help
```

Make sure the `data/` directory exists before writing.

## 3. Run the analysis

```bash
htf analyze --csv data/BTCUSDT_15m.csv --symbol BTCUSDT --ltf 15min --htf 4h --out reports/btc
```

Useful flags:

* `--confluence 0.6` — tighter signal threshold.
* `--set risk_per_trade=0.005 --set stop_atr_mult=2.0` — override any config field.
* `--config my_profile.yaml` — load a YAML/JSON config file (CLI flags win).
* `--max-bars 240` — more candles in the PNG chart.
* `--theme light`, `--no-chart`, `--zip`.
* `--quiet` — print only paths and errors.

For 1,000 bars the run takes well under a second on a laptop; very long
histories scale roughly linearly in the number of bars.

## 4. Using the API with your own file

`POST /analyze` accepts a server-local `csv_path`:

```bash
curl -s -X POST http://localhost:8000/analyze -H 'Content-Type: application/json' \
  -d '{"csv_path":"C:/data/BTCUSDT_15m.csv","symbol":"BTCUSDT","ltf":"15min","htf":"4h"}' \
  | python -c "import sys,json; r=json.load(sys.stdin); print(r['meta']['symbol'], r['summary']['n_bars'])"
```

Place files in a directory the API process can read; validate paths and avoid
exposing arbitrary filesystem access on a public deployment (prefer uploading
to a fixed data directory out-of-band and passing only known filenames).

## 5. Understanding the output

After the run, inspect `reports/btc/report.json`:

* `summary.n_htf_bars` — how many HTF candles were available at all; the last
  forming HTF candle is never used.
* `signals[]` — confirmed signals with bar `index`, `timestamp`, `direction`
  and `score`.
* `trades[]` — entry at the next bar after a signal, ATR stop, R-multiple
  target, fees and slippage included.
* `stats.exit_reasons` — distribution across `target`, `stop`, `timeout`,
  `signal_flip`, `eod`.

## 6. Common pitfalls

* **Future-dated rows** — remove them before running; they distort HTF buckets.
* **Mixed timezones** — convert everything to UTC. Naive timestamps are treated
  as UTC.
* **Cents vs dollars** — `fvg_min_size_pct` and other percentage thresholds
  are scale-free, but `fee_pct`/`slippage_pct` are in percent per side. For BTC
  at 60,000, 4 bps is 0.04, not 0.0004.
* **Weekly / monthly HTF** — supported timeframes include `1w` and `1MS`
  aliases in config, but stick to intraday/daily pairs for the default
  validation rules.
* **Duplicate or gapped bars** — the loader drops duplicates; gaps are allowed
  and simply produce a larger HTF bucket. Inspect `n_bars` vs `n_htf_bars`.

## 7. Sanity checks before trusting a result

1. Run with two cut points and compare `signals` (see `ANTI_REPAINT.md`).
2. Vary `fee_pct` from 0.04 % to 0.10 %; net PnL should drop, trade count should not rise.
3. Inspect the last 25 trades in `trades.csv` and spot-check one against the
   chart: entry should be on the bar after a signal arrow, stop distance should
   be `stop_atr_mult × ATR(14)` at the signal bar.
