---
name: Bug report
about: Report reproducible incorrect behaviour
title: "bug: "
labels: [bug, triage]
assignees: []
---

## What happened

A clear, concise description of the bug.

## Steps to reproduce

```bash
# commands, API request or code snippet
```

## Expected behaviour

What you expected to happen.

## Actual behaviour

What actually happened. Include tracebacks, HTTP status codes and `error_id` from API responses where available.

## Environment

- OS:
- Python version (`python --version`):
- HTF Trading Suite version (`htf version --json`):
- Native modules loaded? Rust / C++ / Go:
- Interface: CLI / FastAPI / dashboard / native

## Data and config

- Demo data (`--demo`) or custom CSV/Parquet? If custom, describe columns and row count (do not attach private data).
- Minimal config / flags / request body:

## Additional context

Logs, screenshots (synthetic data only), or hypotheses. Please remove secrets and account details.
