"""Click + Rich command line interface for HTF Trading Suite."""

from __future__ import annotations

import json
import os
import platform
import sys
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Dict, List, Optional

import click
import pandas as pd
import yaml
from rich.console import Console
from rich.panel import Panel
from rich.table import Table

# Legacy Windows consoles default to cp1252 and crash on arrows / check marks.
for _stream in (sys.stdout, sys.stderr):
    try:
        if (getattr(_stream, "encoding", "") or "").lower().replace("-", "") != "utf8":
            _stream.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[union-attr]
    except Exception:
        pass

from .config import Config, load_config  # noqa: E402
from .data import DataLoader, DataValidationError  # noqa: E402
from .exporter import export_bundle  # noqa: E402
from .grid import RANKABLE_METRICS, grid_search  # noqa: E402
from .native import cpp_version, native_version  # noqa: E402
from .pipeline import run_pipeline  # noqa: E402
from .utils import infer_symbol_from_path  # noqa: E402
from .version import RELEASE_NAME, __version__  # noqa: E402

console = Console()
err_console = Console(stderr=True)

CONTEXT_SETTINGS = {"help_option_names": ["-h", "--help"], "max_content_width": 110}


def _kv_table(rows: List[tuple[str, str]], title: Optional[str] = None, value_style: str = "bold white") -> Table:
    table = Table(show_header=False, box=None, padding=(0, 1), title=title, title_style="bold cyan", expand=True)
    table.add_column("metric", style="dim", no_wrap=True)
    table.add_column("value", style=value_style, justify="right")
    for key, value in rows:
        table.add_row(str(key), str(value))
    return table


def _parse_overrides(items: tuple[str, ...]) -> Dict[str, Any]:
    out: Dict[str, Any] = {}
    for item in items:
        if "=" not in item:
            raise click.BadParameter(f"--set expects KEY=VALUE, got {item!r}")
        key, raw = item.split("=", 1)
        key = key.strip()
        try:
            value = yaml.safe_load(raw)
        except Exception:
            value = raw
        out[key] = value
    return out


def _load_frame(csv_path: Optional[str], rows: int, seed: int, symbol: Optional[str]) -> tuple[pd.DataFrame, str]:
    if csv_path:
        df = DataLoader.load_csv(csv_path, auto_fix=True)
        return df, symbol or infer_symbol_from_path(csv_path)
    df = DataLoader.synthetic(n=rows, seed=seed, symbol=symbol or "SYNTH")
    return df, symbol or "SYNTH"


def _render_analysis(result: Dict[str, Any]) -> None:
    summary = result["summary"]
    stats = result["stats"]
    dr = result["dealing_range"]
    cfg = result["config"]
    meta = result["meta"]

    title = f"[bold cyan]HTF Suite Analysis[/]  [dim]{meta.get('symbol')} · {cfg['ltf']} → {cfg['htf']} · run {result['run_id']}[/]"
    summary_rows = [
        ("LTF / HTF", f"{cfg['ltf']} → {cfg['htf']}"),
        ("LTF bars", f"{summary['n_bars']:,}"),
        ("HTF bars", f"{summary['n_htf_bars']:,}"),
        ("Swings", f"{summary['n_swings']:,}"),
        ("Structure events", f"{summary['n_structure_events']:,}"),
        ("Order blocks", f"{summary['n_order_blocks']:,}"),
        ("FVGs", f"{summary['n_fvgs']:,}"),
        ("Liquidity levels", f"{summary['n_liquidity_levels']:,}"),
        ("Sweeps", f"{summary['n_sweeps']:,}"),
        ("Signals", f"{summary['n_signals']:,}  [dim]({summary['n_long_signals']} long / {summary['n_short_signals']} short)[/]"),
        ("Dealing range", f"[{dr['low']:.4f}, {dr['high']:.4f}]  pos={dr['position_pct']:.2f}  {dr['zone']}"),
    ]
    console.print(Panel(_kv_table(summary_rows), title=title, border_style="cyan", padding=(1, 2)))

    pf = stats.get("profit_factor", 0.0)
    pf_text = "∞" if isinstance(pf, float) and pf == float("inf") else f"{pf:.2f}"
    color = "green" if stats.get("net_pnl", 0.0) >= 0 else "red"
    stats_rows = [
        ("Trades", f"{stats['n_trades']}  [dim]({stats.get('n_wins', 0)}W / {stats.get('n_losses', 0)}L)[/]"),
        ("Win rate", f"{stats['win_rate'] * 100:.2f}%"),
        ("Profit factor", pf_text),
        ("Net PnL", f"[{color}]{stats['net_pnl']:,.2f} ({stats['net_pnl_pct']:+.2f}%)[/]"),
        ("Avg R", f"{stats['avg_r']:.2f}"),
        ("Expectancy / trade", f"{stats['expectancy']:,.2f}"),
        ("Max drawdown", f"{stats['max_drawdown_pct']:.2f}%"),
        ("Sharpe / Sortino", f"{stats['sharpe']:.2f} / {stats['sortino']:.2f}"),
        ("Calmar / Recovery", f"{stats.get('calmar', 0.0):.2f} / {stats.get('recovery_factor', 0.0):.2f}"),
        ("Final equity", f"{stats['final_equity']:,.2f}"),
        ("Avg bars held", f"{stats['avg_bars_held']:.1f}"),
        ("Exit reasons", str(stats.get("exit_reasons", {}))),
    ]
    console.print(Panel(_kv_table(stats_rows), title="[bold]Backtest Stats[/]", border_style="green" if stats.get("net_pnl", 0.0) >= 0 else "red", padding=(1, 2)))

    trades = result.get("trades", [])
    if trades:
        table = Table(title="Recent Trades", title_style="bold", header_style="bold cyan", border_style="dim")
        for col in ("#", "Direction", "Entry", "Exit", "Entry px", "Exit px", "PnL", "R", "Bars", "Reason"):
            table.add_column(col, justify="right" if col not in {"Direction", "Reason"} else "left", no_wrap=True)
        for idx, trade in enumerate(trades[-6:], start=len(trades) - min(6, len(trades)) + 1):
            style = "green" if trade.pnl >= 0 else "red"
            table.add_row(
                str(idx),
                f"[{style}]{trade.direction}[/]",
                trade.entry_time.strftime("%d %b %H:%M"),
                trade.exit_time.strftime("%d %b %H:%M"),
                f"{trade.entry_price:,.4f}",
                f"{trade.exit_price:,.4f}",
                f"[{style}]{trade.pnl:+,.2f}[/]",
                f"{trade.r_multiple:+.2f}",
                str(trade.bars_held),
                trade.exit_reason,
            )
        console.print(table)


@click.group(context_settings=CONTEXT_SETTINGS)
@click.version_option(version=__version__, prog_name="htf", message="%(prog)s %(version)s — " + RELEASE_NAME)
def cli() -> None:
    """HTF Trading Suite — anti-repaint higher-timeframe confluence engine.

    Analyze multi-timeframe structure, score nine confluence factors, and
    backtest ATR-defined trades with one reproducible pipeline.
    """


@cli.command()
@click.option("--csv", "csv_path", type=click.Path(exists=True, dir_okay=False, path_type=str), default=None,
              help="Path to OHLCV CSV/Parquet. Omit to use the built-in synthetic demo.")
@click.option("--demo", is_flag=True, help="Explicitly use synthetic demo data (default when --csv is omitted).")
@click.option("--rows", type=click.IntRange(50, 200000), default=4000, show_default=True, help="Synthetic demo bars.")
@click.option("--seed", type=int, default=None, help="Synthetic data / runtime seed (default 42).")
@click.option("--symbol", default=None, help="Symbol label for the report.")
@click.option("--ltf", default=None, help="Low timeframe, e.g. 15min, 5min, 1h.")
@click.option("--htf", default=None, help="Higher timeframe, e.g. 4h, 1d.")
@click.option("--config", "config_path", type=click.Path(exists=True, dir_okay=False, path_type=str), default=None,
              help="YAML or JSON config file.")
@click.option("--confluence", type=float, default=None, help="Confluence threshold (0-1).")
@click.option("--set", "overrides", multiple=True, metavar="KEY=VALUE", help="Override any config field (repeatable).")
@click.option("--out", type=click.Path(file_okay=False, path_type=str), default="htf-output", show_default=True,
              help="Output directory for report, CSVs and chart.")
@click.option("--chart/--no-chart", default=True, show_default=True, help="Render the candlestick chart.")
@click.option("--zip/--no-zip", "make_zip", default=False, help="Also write a zip bundle.")
@click.option("--max-bars", type=click.IntRange(30, 2000), default=160, show_default=True, help="Bars shown in the chart.")
@click.option("--theme", type=click.Choice(["dark", "light"]), default="dark", show_default=True, help="Chart theme.")
@click.option("--quiet", is_flag=True, help="Suppress panels (errors and file paths only).")
def analyze(csv_path, demo, rows, seed, symbol, ltf, htf, config_path, confluence, overrides,
            out, chart, make_zip, max_bars, theme, quiet) -> None:
    """Run the full analysis pipeline and export a report bundle.

    \b
    Examples:
      htf analyze --demo
      htf analyze --csv data/BTCUSDT_15m.csv --htf 4h --out reports/btc
      htf analyze --config configs/conservative.yaml --rows 6000 --zip
    """
    try:
        cli_overrides = _parse_overrides(overrides)
        for key, value in (("ltf", ltf), ("htf", htf), ("seed", seed), ("confluence_threshold", confluence)):
            if value is not None:
                cli_overrides[key] = value
        cfg = load_config(config_path, cli_overrides, use_env=True)
        df, resolved_symbol = _load_frame(None if demo else csv_path, rows, cfg.seed, symbol)
        with console.status("[bold cyan]Running anti-repaint HTF pipeline…", spinner="dots") as status:
            if quiet:
                status.stop()
            result = run_pipeline(df, cfg, symbol=resolved_symbol)
        if not quiet:
            _render_analysis(result)
        with console.status("[bold cyan]Exporting report bundle…", spinner="dots") as status:
            if quiet:
                status.stop()
            paths = export_bundle(result, out, chart=chart, make_zip=make_zip, chart_theme=theme)
            if chart and "chart" in paths:
                # Re-render with the requested window size.
                from .viz import plot_analysis

                paths["chart"] = plot_analysis(result, paths["chart"], max_bars=max_bars, theme=theme)
    except (ValueError, DataValidationError, FileNotFoundError) as exc:
        raise click.ClickException(str(exc)) from exc
    except Exception as exc:  # pragma: no cover - defensive CLI boundary
        raise click.ClickException(f"analysis failed: {exc}") from exc

    labels = {
        "report": "Report", "signals": "Signals CSV", "trades": "Trades CSV", "equity": "Equity CSV",
        "config": "Config", "citation": "Citation", "chart": "Chart", "zip": "Bundle",
    }
    for key, label in labels.items():
        if key in paths and paths[key].exists():
            console.print(f"[green]✓[/] {label}: [bold]{paths[key]}[/]")
    if not quiet:
        console.print(f"[dim]Outputs in {Path(out).resolve()}[/]")


@cli.command()
@click.option("--host", default="0.0.0.0", show_default=True, help="Bind address.")
@click.option("--port", type=click.IntRange(1, 65535), default=8000, show_default=True, help="Bind port.")
@click.option("--reload", is_flag=True, help="Auto-reload (development only).")
@click.option("--log-level", type=click.Choice(["critical", "error", "warning", "info", "debug"]), default="info", show_default=True)
def serve(host, port, reload, log_level) -> None:
    """Start the FastAPI service (OpenAPI docs at /docs)."""
    try:
        import uvicorn
    except ImportError as exc:  # pragma: no cover
        raise click.ClickException("uvicorn is required: pip install 'htf-suite[api]'") from exc
    console.print(f"[bold cyan]HTF Suite API[/] → [bold]http://{host}:{port}[/]  [dim]docs: /docs[/]")
    uvicorn.run("htf_suite.api:app", host=host, port=port, reload=reload, log_level=log_level)


@cli.command()
@click.option("--json", "as_json", is_flag=True, help="Print machine-readable JSON.")
def version(as_json) -> None:
    """Show version and runtime/engine information."""
    info = {
        "version": __version__,
        "release": RELEASE_NAME,
        "python": platform.python_version(),
        "platform": platform.platform(),
        "rust": native_version() or "unavailable (Python fallback)",
        "cpp": cpp_version() or "unavailable (Python fallback)",
        "go": "1.0.0 (source)",
        "license": "MIT (core) / Apache-2.0 (native modules)",
    }
    if as_json:
        click.echo(json.dumps(info, indent=2))
        return
    rows = [(k, str(v)) for k, v in info.items()]
    console.print(Panel(_kv_table(rows), title=f"[bold cyan]HTF Trading Suite v{__version__}[/]", border_style="cyan", padding=(1, 2)))


@cli.command()
@click.option("--csv", "csv_path", type=click.Path(exists=True, dir_okay=False, path_type=str), default=None,
              help="OHLCV CSV/Parquet. Omit to use synthetic demo data.")
@click.option("--rows", type=click.IntRange(50, 100000), default=2000, show_default=True, help="Synthetic bars when no CSV.")
@click.option("--seed", type=int, default=42, show_default=True)
@click.option("--config", "config_path", type=click.Path(exists=True, dir_okay=False, path_type=str), default=None)
@click.option("--grid-file", type=click.Path(exists=True, dir_okay=False, path_type=str), default=None,
              help="JSON/YAML mapping of config field -> list of values.")
@click.option("--metric", type=click.Choice(sorted(RANKABLE_METRICS)), default="sharpe", show_default=True)
@click.option("--backend", type=click.Choice(["python", "cpp"]), default="python", show_default=True)
@click.option("--top", type=click.IntRange(1, 100), default=10, show_default=True, help="Rows shown in the ranking table.")
@click.option("--out", type=click.Path(file_okay=False, path_type=str), default=None, help="Directory for grid_results.json/.csv.")
def grid(csv_path, rows, seed, config_path, grid_file, metric, backend, top, out) -> None:
    """Run a parameter grid search and rank combinations by a metric.

    \b
    Example:
      htf grid --grid-file configs/grid_small.yaml --metric sharpe --out reports/grid1
    """
    base = load_config(config_path, {"seed": seed}, use_env=True)
    if grid_file:
        try:
            raw = Path(grid_file).read_text(encoding="utf-8")
            grid_spec = json.loads(raw) if grid_file.lower().endswith(".json") else yaml.safe_load(raw)
        except Exception as exc:
            raise click.ClickException(f"cannot read grid file: {exc}") from exc
        if not isinstance(grid_spec, dict) or not grid_spec:
            raise click.ClickException("grid file must contain a non-empty mapping of parameter -> list of values")
    else:
        grid_spec = {
            "stop_atr_mult": [1.0, 1.5, 2.0],
            "target_r_mult": [1.5, 2.0, 2.5],
            "confluence_threshold": [0.5, 0.55, 0.6],
        }
    try:
        df, symbol = _load_frame(csv_path, rows, seed, None)
        with console.status(f"[bold cyan]Running grid search ({metric})…", spinner="dots"):
            result = grid_search(df, base, grid_spec, metric=metric, backend=backend, symbol=symbol, max_results=None)
    except ValueError as exc:
        raise click.ClickException(str(exc)) from exc

    table = Table(title=f"Grid Search — {len(result['results'])} evaluated · ranked by {metric}", title_style="bold cyan", border_style="dim")
    param_cols = list(grid_spec.keys())
    for col in param_cols:
        table.add_column(col, justify="right", no_wrap=True)
    table.add_column(metric, justify="right", style="bold")
    for row_metric in ("net_pnl", "net_pnl_pct", "win_rate", "profit_factor", "max_drawdown_pct", "n_trades"):
        table.add_column(row_metric, justify="right", no_wrap=True)
    for row in result["results"][:top]:
        stats = row["stats"]
        values = [str(row["params"].get(k, "")) for k in param_cols]
        pf = stats.get("profit_factor")
        table.add_row(
            *values,
            _fmt_score(row.get("score")),
            _fmt_num(stats.get("net_pnl")),
            f"{float(stats.get('net_pnl_pct') or 0.0):+.2f}%",
            f"{float(stats.get('win_rate') or 0.0) * 100:.1f}%",
            "∞" if pf is None else f"{float(pf):.2f}",
            f"{float(stats.get('max_drawdown_pct') or 0.0):.2f}%",
            str(stats.get("n_trades", 0)),
        )
    console.print(table)
    best = result.get("best")
    if best:
        console.print(Panel(
            _kv_table([("Best params", json.dumps(best["params"], sort_keys=True)), (metric, _fmt_score(best.get("score")))]),
            title="[bold]Best Combination[/]", border_style="green", padding=(0, 2),
        ))
    if out:
        out_path = Path(out)
        out_path.mkdir(parents=True, exist_ok=True)
        (out_path / "grid_results.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
        flat_rows = []
        for row in result["results"]:
            flat = {"rank": len(flat_rows) + 1}
            flat.update(row["params"])
            flat["score"] = row.get("score")
            for key in ("net_pnl", "net_pnl_pct", "win_rate", "profit_factor", "max_drawdown_pct", "sharpe", "sortino", "avg_r", "n_trades"):
                flat[key] = row["stats"].get(key)
            flat_rows.append(flat)
        pd.DataFrame(flat_rows).to_csv(out_path / "grid_results.csv", index=False)
        console.print(f"[green]✓[/] Grid JSON: [bold]{out_path / 'grid_results.json'}[/]")
        console.print(f"[green]✓[/] Grid CSV: [bold]{out_path / 'grid_results.csv'}[/]")


def _fmt_score(value: Any) -> str:
    if value is None:
        return "∞" if value != -float("inf") else "—"
    try:
        f = float(value)
    except (TypeError, ValueError):
        return str(value)
    if f == float("inf"):
        return "∞"
    if f == float("-inf"):
        return "—"
    return f"{f:,.4f}" if abs(f) < 1000 else f"{f:,.2f}"


def _fmt_num(value: Any) -> str:
    try:
        return f"{float(value):+,.2f}"
    except (TypeError, ValueError):
        return str(value)


# --------------------------------------------------------------------------- fetch helpers
_BINANCE_INTERVALS = {
    "1m": "1m", "1min": "1m", "3m": "3m", "5m": "5m", "5min": "5m", "15m": "15m", "15min": "15m",
    "30m": "30m", "1h": "1h", "2h": "2h", "4h": "4h", "6h": "6h", "8h": "8h", "12h": "12h", "1d": "1d",
    "1D": "1d", "1w": "1w", "1W": "1w",
}
_BYBIT_INTERVALS = {"1m": "1", "1min": "1", "5m": "5", "5min": "5", "15m": "15", "15min": "15", "30m": "30",
                    "1h": "60", "4h": "240", "1d": "D", "1D": "D", "1w": "W", "1W": "W"}


def _http_get_json(url: str, timeout: float = 20.0) -> Any:
    req = urllib.request.Request(url, headers={"User-Agent": "htf-suite/1.0", "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as response:  # noqa: S310 - fixed trusted endpoints
        return json.loads(response.read().decode("utf-8"))


def _fetch_binance(symbol: str, timeframe: str, limit: int) -> pd.DataFrame:
    interval = _BINANCE_INTERVALS.get(timeframe, timeframe)
    rows: List[List[Any]] = []
    end_time: Optional[int] = None
    while len(rows) < limit:
        batch = min(1000, limit - len(rows))
        params = {"symbol": symbol.upper(), "interval": interval, "limit": batch}
        if end_time is not None:
            params["endTime"] = end_time
        url = "https://api.binance.com/api/v3/klines?" + urllib.parse.urlencode(params)
        data = _http_get_json(url)
        if not isinstance(data, list) or not data:
            break
        rows = data + rows
        if len(data) < batch:
            break
        end_time = int(data[0][0]) - 1
    rows = rows[-limit:]
    df = pd.DataFrame(
        [
            {
                "timestamp": pd.to_datetime(int(r[0]), unit="ms", utc=True),
                "open": float(r[1]), "high": float(r[2]), "low": float(r[3]),
                "close": float(r[4]), "volume": float(r[5]),
            }
            for r in rows
        ]
    )
    return DataLoader.validate(df, auto_fix=True) if len(df) else df


def _fetch_bybit(symbol: str, timeframe: str, limit: int) -> pd.DataFrame:
    interval = _BYBIT_INTERVALS.get(timeframe, timeframe)
    params = {"category": "linear", "symbol": symbol.upper(), "interval": interval, "limit": min(1000, max(1, limit))}
    url = "https://api.bybit.com/v5/market/kline?" + urllib.parse.urlencode(params)
    payload = _http_get_json(url)
    items = (payload.get("result") or {}).get("list") or []
    rows = sorted(items, key=lambda r: int(r[0]))[-limit:]
    df = pd.DataFrame(
        [
            {
                "timestamp": pd.to_datetime(int(r[0]), unit="ms", utc=True),
                "open": float(r[1]), "high": float(r[2]), "low": float(r[3]),
                "close": float(r[4]), "volume": float(r[5]),
            }
            for r in rows
        ]
    )
    return DataLoader.validate(df, auto_fix=True) if len(df) else df


def _fetch_from_service(base_url: str, symbol: str, exchange: str, timeframe: str, limit: int) -> pd.DataFrame:
    query = urllib.parse.urlencode({"symbol": symbol.upper(), "exchange": exchange, "timeframe": timeframe, "limit": limit})
    url = base_url.rstrip("/") + "/ohlcv?" + query
    payload = _http_get_json(url)
    items = payload.get("candles") or payload.get("data") or []
    df = pd.DataFrame(items)
    if df.empty:
        return df
    return DataLoader.validate(df, auto_fix=True)


@cli.command()
@click.option("--symbol", default="BTCUSDT", show_default=True, help="Trading pair, e.g. BTCUSDT.")
@click.option("--exchange", type=click.Choice(["binance", "bybit", "service"]), default="binance", show_default=True,
              help="Data source. 'service' calls the Go gateway at HTF_FETCHER_URL or --url.")
@click.option("--timeframe", default="15min", show_default=True, help="Candle timeframe, e.g. 15min, 1h, 4h, 1d.")
@click.option("--limit", type=click.IntRange(1, 100000), default=1000, show_default=True, help="Number of candles.")
@click.option("--out", type=click.Path(dir_okay=False, path_type=str), default=None, help="Output CSV path.")
@click.option("--url", default=None, help="Base URL of the Go fetcher service (or env HTF_FETCHER_URL).")
def fetch(symbol, exchange, timeframe, limit, out, url) -> None:
    """Download live OHLCV candles from Binance, Bybit, or the Go fetcher service.

    \b
    Examples:
      htf fetch --symbol BTCUSDT --timeframe 15min --limit 2000 --out data/BTCUSDT_15m.csv
      htf fetch --exchange service --url http://localhost:8080 --symbol ETHUSDT
    """
    base_url = url or os.environ.get("HTF_FETCHER_URL")
    try:
        with console.status(f"[bold cyan]Fetching {symbol} {timeframe} from {exchange}…", spinner="dots"):
            if exchange == "service" or (base_url and exchange != "bybit"):
                if not base_url:
                    raise click.ClickException("service exchange requires --url or HTF_FETCHER_URL")
                df = _fetch_from_service(base_url, symbol, "binance" if exchange == "service" else exchange, timeframe, limit)
            elif exchange == "bybit":
                df = _fetch_bybit(symbol, timeframe, limit)
            else:
                df = _fetch_binance(symbol, timeframe, limit)
    except click.ClickException:
        raise
    except Exception as exc:
        raise click.ClickException(f"fetch failed: {exc}") from exc
    if df is None or len(df) == 0:
        raise click.ClickException("fetch returned no candles")
    out_path = Path(out) if out else Path("data") / f"{symbol.upper()}_{timeframe}.csv"
    DataLoader.save_csv(df, out_path)
    console.print(Panel(
        _kv_table([
            ("Source", exchange), ("Symbol", symbol.upper()), ("Timeframe", timeframe),
            ("Candles", f"{len(df):,}"),
            ("Range", f"{df['timestamp'].iloc[0].isoformat()} → {df['timestamp'].iloc[-1].isoformat()}"),
            ("Saved", str(out_path)),
        ]),
        title="[bold cyan]Fetch Complete[/]", border_style="cyan", padding=(0, 2),
    ))


@cli.command("plugins")
def plugins_cmd() -> None:
    """List registered plugins (including entry points)."""
    from .plugins import list_plugins

    infos = list_plugins()
    table = Table(title="Registered Plugins", border_style="dim", header_style="bold cyan")
    for col in ("name", "kind", "version", "description"):
        table.add_column(col)
    for info in infos:
        table.add_row(str(info.get("name", "")), str(info.get("kind", "")), str(info.get("version", "")), str(info.get("description", "")))
    if not infos:
        console.print("[dim]No plugins registered. Define one with @plugin from htf_suite.plugins.[/]")
    else:
        console.print(table)


def main() -> None:
    cli()


if __name__ == "__main__":  # pragma: no cover
    main()
