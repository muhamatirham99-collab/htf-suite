"""Report and data export helpers (JSON, CSV, BibTeX, ZIP bundles)."""

from __future__ import annotations

import json
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Mapping, Optional

import pandas as pd

from .config import FACTOR_COLUMNS, FACTOR_NAMES
from .pipeline import build_payload
from .utils import to_jsonable
from .version import __version__

TRADE_COLUMNS = [
    "entry_index", "exit_index", "entry_time", "exit_time", "direction", "entry_price",
    "exit_price", "stop", "target", "pnl", "pnl_pct", "r_multiple", "exit_reason",
    "bars_held", "size", "fees",
]

SIGNAL_EXPORT_COLUMNS = [
    "timestamp", "open", "high", "low", "close", "volume", "htf_close", "htf_ema20",
    "score", *[FACTOR_COLUMNS[name] for name in FACTOR_NAMES], "signal", "long_signal", "short_signal",
]


def _utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def build_report(result: Mapping[str, Any]) -> Dict[str, Any]:
    """Build the complete JSON report (strict-JSON-safe)."""

    payload = build_payload(result)
    report = {
        "meta": {
            **payload.get("meta", {}),
            "generated_at": _utc_now(),
            "engine_version": __version__,
        },
        "config": payload.get("config", {}),
        "summary": payload.get("summary", {}),
        "dealing_range": payload.get("dealing_range", {}),
        "stats": payload.get("stats", {}),
        "signals": payload.get("signals", []),
        "trades": payload.get("trades", []),
        "structure_events": payload.get("structure_events", []),
        "order_blocks": payload.get("order_blocks", []),
        "fvgs": payload.get("fvgs", []),
        "liquidity_levels": payload.get("liquidity_levels", []),
        "sweeps": payload.get("sweeps", []),
    }
    return to_jsonable(report)


def write_json(obj: Any, path: str | Path) -> Path:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    with p.open("w", encoding="utf-8") as fh:
        json.dump(to_jsonable(obj), fh, ensure_ascii=False, indent=2, allow_nan=False)
    return p


def write_report(result: Mapping[str, Any], path: str | Path) -> Path:
    return write_json(build_report(result), path)


def write_config_json(result: Mapping[str, Any], path: str | Path) -> Path:
    return write_json(result.get("config", {}), path)


def write_signals_csv(result: Mapping[str, Any], path: str | Path, *, all_bars: bool = True) -> Path:
    """Write per-bar signals (score, factors, signal label) to CSV."""

    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    df = result["df_signals"].copy()
    available = [c for c in SIGNAL_EXPORT_COLUMNS if c in df.columns]
    out = df[available].copy()
    if "timestamp" in out.columns:
        out["timestamp"] = pd.to_datetime(out["timestamp"], utc=True).dt.strftime("%Y-%m-%dT%H:%M:%SZ")
    if not all_bars and "signal" in out.columns:
        out = out[out["signal"].astype(str).str.len() > 0]
    out.to_csv(p, index=False)
    return p


def write_trades_csv(result: Mapping[str, Any], path: str | Path) -> Path:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    trades = [t.to_dict() if hasattr(t, "to_dict") else to_jsonable(t) for t in result.get("trades", [])]
    if not trades:
        df = pd.DataFrame(columns=TRADE_COLUMNS)
    else:
        df = pd.DataFrame(trades)
        ordered = [c for c in TRADE_COLUMNS if c in df.columns] + [c for c in df.columns if c not in TRADE_COLUMNS]
        df = df[ordered]
    df.to_csv(p, index=False)
    return p


def write_equity_csv(result: Mapping[str, Any], path: str | Path) -> Path:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    curve = pd.Series(result.get("equity_curve", []), dtype="float64")
    timestamps = pd.Series(result.get("equity_timestamps", []))
    if len(timestamps) != len(curve):
        timestamps = pd.Series([], dtype="object")
    if len(curve) == 0:
        df = pd.DataFrame(columns=["timestamp", "equity", "drawdown_pct"])
    else:
        ts = pd.to_datetime(timestamps, utc=True, errors="coerce").dt.strftime("%Y-%m-%dT%H:%M:%SZ")
        peaks = curve.cummax()
        dd = (curve - peaks) / peaks.replace(0.0, pd.NA) * 100.0
        df = pd.DataFrame({"timestamp": ts, "equity": curve.astype(float), "drawdown_pct": dd.astype(float)})
    df.to_csv(p, index=False)
    return p


def bibtex_citation(version: str = __version__, year: int = 2026) -> str:
    return (
        "@software{htf_suite,\n"
        "  title        = {HTF Trading Suite: Multi-Language Edition},\n"
        "  author       = {{HTF Suite Contributors}},\n"
        f"  year         = {{{year}}},\n"
        f"  version      = {{{version}}},\n"
        "  publisher    = {GitHub},\n"
        "  url          = {https://github.com/muhamatirham99-collab/htf-suite},\n"
        "  note         = {Python, Rust, C++, Go and TypeScript. MIT (core) / Apache-2.0 (native modules).}\n"
        "}\n"
    )


def write_bibtex(path: str | Path, version: str = __version__) -> Path:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(bibtex_citation(version=version), encoding="utf-8")
    return p


def export_bundle(
    result: Mapping[str, Any],
    out_dir: str | Path,
    *,
    chart: bool = True,
    make_zip: bool = False,
    chart_theme: str = "dark",
) -> Dict[str, Path]:
    """Write the full export bundle (report, CSVs, config, citation, chart)."""

    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    paths: Dict[str, Path] = {}
    paths["report"] = write_report(result, out / "report.json")
    paths["signals"] = write_signals_csv(result, out / "signals.csv")
    paths["trades"] = write_trades_csv(result, out / "trades.csv")
    paths["equity"] = write_equity_csv(result, out / "equity.csv")
    paths["config"] = write_config_json(result, out / "config.json")
    paths["citation"] = write_bibtex(out / "CITATION.bib")

    if chart:
        try:
            from .viz import plot_analysis

            paths["chart"] = plot_analysis(result, out / "chart.png", theme=chart_theme)
        except Exception as exc:  # pragma: no cover - plotting is best-effort in export
            (out / "chart_error.txt").write_text(str(exc), encoding="utf-8")

    # A short human-readable index for researchers opening the folder.
    summary = result.get("summary", {})
    stats = result.get("stats", {})
    lines = [
        "HTF Trading Suite — analysis bundle",
        "===================================",
        f"Run ID: {result.get('run_id', 'n/a')}",
        f"Bars: {summary.get('n_bars', 'n/a')}  |  HTF bars: {summary.get('n_htf_bars', 'n/a')}",
        f"Signals: {summary.get('n_signals', 'n/a')}  |  Trades: {summary.get('n_trades', 'n/a')}",
        f"Win rate: {float(stats.get('win_rate', 0.0)) * 100:.2f}%  |  Profit factor: {stats.get('profit_factor', 'n/a')}",
        f"Net PnL: {stats.get('net_pnl', 0.0):.2f} ({stats.get('net_pnl_pct', 0.0):.2f}%)",
        "",
        "Files: report.json, signals.csv, trades.csv, equity.csv, config.json, CITATION.bib, chart.png",
    ]
    paths["readme"] = out / "README.txt"
    paths["readme"].write_text("\n".join(lines) + "\n", encoding="utf-8")

    if make_zip:
        zip_path = out / f"htf_suite_{result.get('run_id', 'run')}.zip"
        with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            for name, path in paths.items():
                if path.exists():
                    zf.write(path, arcname=path.name)
        paths["zip"] = zip_path
    return paths


# Backwards-friendly aliases
export_report = write_report
export_signals = write_signals_csv
export_trades = write_trades_csv


__all__ = [
    "build_report",
    "write_json",
    "write_report",
    "write_config_json",
    "write_signals_csv",
    "write_trades_csv",
    "write_equity_csv",
    "write_bibtex",
    "bibtex_citation",
    "export_bundle",
    "export_report",
    "export_signals",
    "export_trades",
]
