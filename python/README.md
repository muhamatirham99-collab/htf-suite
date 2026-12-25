# HTF Suite — Python package

The Python package is the reference implementation of the HTF Trading Suite:
an anti-repaint multi-timeframe confluence engine, ATR backtester, CLI, and
FastAPI server.

```bash
pip install -e ".[all,dev]"     # from this directory, with API + tests
htf analyze --demo --rows 4000  # full pipeline on reproducible synthetic data
pytest -q                       # 135 tests, including anti-repaint proofs
```

See the [repository README](https://github.com/muhamatirham99-collab/htf-suite#readme)
for the complete quickstart, architecture and documentation.
