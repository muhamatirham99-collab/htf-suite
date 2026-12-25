"""Deterministic parameter grid search (Python reference; optional C++ engine)."""

from __future__ import annotations

import itertools
import json
import logging
import math
import os
import subprocess
import tempfile
import uuid
from pathlib import Path
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence

import pandas as pd

from .config import Config
from .data import DataLoader
from .native import cpp_binary
from .pipeline import run_pipeline
from .utils import to_jsonable

logger = logging.getLogger("htf_suite.grid")

RANKABLE_METRICS = {
    "sharpe", "sortino", "profit_factor", "net_pnl", "net_pnl_pct", "win_rate",
    "avg_r", "expectancy", "calmar", "recovery_factor", "max_drawdown_pct",
    "final_equity",
}


def _metric_value(stats: Mapping[str, Any], metric: str) -> float:
    value = stats.get(metric)
    if value is None:
        return -math.inf
    try:
        f = float(value)
    except (TypeError, ValueError):
        return -math.inf
    if math.isnan(f):
        return -math.inf
    return f


def expand_grid(grid: Mapping[str, Sequence[Any]]) -> List[Dict[str, Any]]:
    """Expand ``{param: [values]}`` into a deterministic list of combinations."""

    if not grid:
        return [{}]
    keys = list(grid.keys())
    value_lists = []
    for key in keys:
        values = grid[key]
        if not isinstance(values, (list, tuple)) or len(values) == 0:
            raise ValueError(f"grid parameter {key!r} must be a non-empty list")
        value_lists.append(list(values))
    combos = []
    for values in itertools.product(*value_lists):
        combos.append(dict(zip(keys, values)))
    return combos


def _run_cpp_grid(
    df: pd.DataFrame,
    base: Config,
    grid: Mapping[str, Sequence[Any]],
    metric: str,
) -> Optional[Dict[str, Any]]:
    binary = cpp_binary()
    if binary is None:
        return None
    with tempfile.TemporaryDirectory(prefix="htf_grid_") as tmp:
        csv_path = Path(tmp) / "data.csv"
        DataLoader.save_csv(df, csv_path)
        request = {
            "csv_path": str(csv_path),
            "base_config": base.to_dict(),
            "grid": {k: list(v) for k, v in grid.items()},
            "metric": metric,
        }
        proc = subprocess.run(
            [str(binary)],
            input=json.dumps(request).encode("utf-8"),
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=600,
            check=False,
        )
        if proc.returncode != 0:
            logger.warning("C++ grid engine failed (%s): %s", proc.returncode, proc.stderr.decode("utf-8", "replace")[:300])
            return None
        try:
            payload = json.loads(proc.stdout.decode("utf-8"))
        except Exception as exc:
            logger.warning("C++ grid engine returned invalid JSON: %s", exc)
            return None
        if not isinstance(payload, dict) or "best" not in payload:
            return None
        payload.setdefault("job_id", "grid_" + uuid.uuid4().hex[:12])
        payload.setdefault("metric", metric)
        payload.setdefault("backend", "cpp")
        return payload


def grid_search(
    df: pd.DataFrame,
    base_config: Optional[Config | Mapping[str, Any]] = None,
    grid: Optional[Mapping[str, Sequence[Any]]] = None,
    *,
    metric: str = "sharpe",
    backend: str = "python",
    symbol: Optional[str] = None,
    max_results: Optional[int] = None,
) -> Dict[str, Any]:
    """Exhaustively evaluate parameter combinations and rank by ``metric``.

    ``backend='cpp'`` uses the compiled ``htf_grid`` binary when available and
    falls back to the Python engine otherwise. Every combination runs the full
    anti-repaint pipeline on the same data so results are directly comparable.
    """

    if metric not in RANKABLE_METRICS:
        raise ValueError(f"metric must be one of {sorted(RANKABLE_METRICS)}")
    if isinstance(base_config, Mapping):
        base = Config.from_dict(base_config)
    else:
        base = base_config or Config()
    grid = dict(grid or {})
    combos = expand_grid(grid)
    if not combos:
        raise ValueError("grid produced no combinations")

    backend = (backend or "python").lower()
    if backend not in {"python", "cpp"}:
        raise ValueError("backend must be 'python' or 'cpp'")
    if backend == "cpp":
        cpp_result = _run_cpp_grid(df, base, grid, metric)
        if cpp_result is not None:
            return cpp_result

    results: List[Dict[str, Any]] = []
    completed = 0
    for params in combos:
        data = base.to_dict()
        data.update(params)
        try:
            cfg = Config.from_dict(data)
        except ValueError as exc:
            logger.debug("Skipping invalid grid combination %s: %s", params, exc)
            continue
        result = run_pipeline(df, cfg, include_backtest=True, symbol=symbol)
        stats = result["stats"]
        score = _metric_value(stats, metric)
        completed += 1
        results.append(
            {
                "params": dict(params),
                "score": score,
                "stats": to_jsonable(stats),
                "summary": to_jsonable(result["summary"]),
            }
        )

    results.sort(key=lambda r: (_metric_value(r["stats"], metric), json.dumps(r["params"], sort_keys=True)), reverse=True)
    best = None
    if results:
        top = results[0]
        best = {"params": top["params"], "score": top["score"], "stats": top["stats"]}
    trimmed = results if max_results is None else results[: max(0, int(max_results))]
    return to_jsonable(
        {
            "job_id": "grid_" + uuid.uuid4().hex[:12],
            "metric": metric,
            "backend": "python",
            "n_combinations": len(combos),
            "n_completed": completed,
            "best": best,
            "results": trimmed,
        }
    )


__all__ = ["grid_search", "expand_grid", "RANKABLE_METRICS"]
