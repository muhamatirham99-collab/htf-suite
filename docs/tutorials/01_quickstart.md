# Tutorial 1 — From clone to dashboard in 10 minutes

**Goal:** install the suite, run the deterministic demo, inspect the export
bundle, start the API and dashboard, and trigger an analysis from the browser.

## 1. Install

```bash
git clone https://github.com/muhamatirham99-collab/htf-suite.git
cd htf-suite
python -m venv .venv
# Windows PowerShell: .venv\Scripts\Activate.ps1
# macOS/Linux: source .venv/bin/activate
pip install -e "python[all,dev]"
```

Verify the install and native fallback status:

```bash
htf version
python -c "import htf_suite; print(htf_suite.__version__)"
```

## 2. First analysis

```bash
htf analyze --demo --rows 4000 --seed 42 --out reports/demo
```

Expect the Rich panels (summary, backtest stats, recent trades) and files:

| File | Content |
| --- | --- |
| `report.json` | Full JSON report (meta, config, summary, structure, signals, trades, stats). |
| `signals.csv` | One row per bar: timestamp, OHLCV, HTF columns, score, all factors, label. |
| `trades.csv` | Closed trade ledger. |
| `equity.csv` | Per-bar equity and drawdown percentage. |
| `config.json` | Resolved configuration snapshot. |
| `CITATION.bib` | BibTeX entry for the run. |
| `chart.png` | Candlestick chart with structure, order blocks, FVGs, signals and equity. |
| `README.txt` | Human-readable bundle index. |

On the default seed-42 4,000-bar demo you should see **250 signals** (183
long, 67 short), **128 trades**, **57.81 % win rate**, **2.105 profit factor**
and **+90.40 % net PnL**. Results are deterministic: rerunning produces the
same numbers.

## 3. Explore the report

```bash
python - <<'PY'
import json
r = json.load(open("reports/demo/report.json", encoding="utf-8"))
print("signals", r["summary"]["n_signals"], "trades", r["stats"]["n_trades"])
print("exit mix", r["stats"]["exit_reasons"])
print("latest signal", r["signals"][-1]["direction"], round(r["signals"][-1]["score"], 3))
print("factors", r["signals"][-1]["factors"])
PY
```

Each factor lives in `[-1, 1]`. Positive HTF trend, a discount range position,
an active FVG or order block, bullish structure and momentum add to a long
score; bearish readings subtract. The weighted sum is clipped to `[-1, 1]` and
compared with `confluence_threshold` (0.55 by default).

## 4. Start the API

```bash
htf serve --host 127.0.0.1 --port 8000
```

In a second terminal:

```bash
curl http://localhost:8000/health
curl -X POST http://localhost:8000/analyze -H "Content-Type: application/json" \
  -d '{"demo":true,"demo_rows":800,"symbol":"BTCUSDT","ltf":"15min","htf":"4h","confluence":0.55}' \
  | python -c "import sys,json; r=json.load(sys.stdin); print(r['summary']['n_signals'], r['stats']['n_trades'], len(r['candles']))"
```

Open http://localhost:8000/docs for the interactive OpenAPI console.

## 5. Start the dashboard

```bash
cd web
npm install
npm run dev
```

Open http://localhost:3000. The page immediately runs a 2,000-bar demo
(`BTCUSDT`, Binance, `15min → 4h`, threshold 0.55). You should see:

1. Stat cards for Net P&L, win rate, profit factor, max drawdown, Sharpe and
   closed trades.
2. A candlestick chart with trade entry circles and R-multiple exits, plus
   signal arrows when you enable the Signals toggle.
3. The score panel on the right with the latest confirmed signal and nine
   factor bars.
4. The trade history table (25 newest rows).

Try changing the symbol to ETHUSDT, lowering the confluence slider to 0.45
and clicking **Run analysis** — more signals and trades should appear.

## 6. Optional: live stream demo

Click **Start live stream** in the controls. The dashboard opens a WebSocket
to FastAPI `/stream`, receives `candle_update` messages every two seconds and
shows a "Live" banner in the score panel. This stream is synthetic in v1.0.0;
it exercises the full browser ↔ API WebSocket path.

## 7. Run the tests

```bash
pytest -q python/tests          # 135 tests
cd web && npm test -- --watchAll=false
```

## Next steps

* [Tutorial 2](02_custom_data.md): analyse your own OHLCV data.
* [Tutorial 3](03_grid_search.md): tune parameters systematically.
* [Tutorial 4](04_plugins.md): add a custom scorer.
* Read [`../ANTI_REPAINT.md`](../ANTI_REPAINT.md) to understand the core guarantee.
