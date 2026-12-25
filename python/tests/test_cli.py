"""Command line interface tests using Click's CliRunner."""

from __future__ import annotations

import json

import pandas as pd
import pytest
from click.testing import CliRunner

from htf_suite import DataLoader
from htf_suite.cli import cli
from htf_suite.version import __version__


@pytest.fixture()
def runner():
    return CliRunner()


def test_version_json(runner):
    result = runner.invoke(cli, ["version", "--json"])
    assert result.exit_code == 0, result.output
    info = json.loads(result.output)
    assert info["version"] == __version__
    assert info["release"] == "Multi-Language GA"
    assert "license" in info and "MIT" in info["license"]


def test_version_panel(runner):
    result = runner.invoke(cli, ["version"])
    assert result.exit_code == 0
    assert __version__ in result.output
    assert "HTF Trading Suite" in result.output


def test_analyze_demo_no_chart_quiet(runner, tmp_path):
    out = tmp_path / "bundle"
    result = runner.invoke(cli, ["analyze", "--demo", "--rows", "400", "--set", "swing_lookback=3",
                                "--out", str(out), "--no-chart", "--quiet"])
    assert result.exit_code == 0, result.output
    for name in ("report.json", "signals.csv", "trades.csv", "equity.csv", "config.json", "CITATION.bib", "README.txt"):
        assert (out / name).exists(), name
    assert not (out / "chart.png").exists()
    report = json.loads((out / "report.json").read_text(encoding="utf-8"))
    assert report["meta"]["version"] == __version__
    assert report["summary"]["n_bars"] == 400
    assert report["config"]["swing_lookback"] == 3
    assert "NaN" not in (out / "report.json").read_text(encoding="utf-8")
    signals = pd.read_csv(out / "signals.csv")
    assert len(signals) == 400
    for col in ("timestamp", "close", "score", "htf_trend", "fvg", "order_block", "structure", "volume_factor",
                "signal", "long_signal", "short_signal"):
        assert col in signals.columns
    trades = pd.read_csv(out / "trades.csv")
    assert len(trades) == report["stats"]["n_trades"]
    equity = pd.read_csv(out / "equity.csv")
    assert len(equity) == 400
    assert "bundled" not in result.output.lower()
    # Zip option creates a bundle.
    out2 = tmp_path / "bundle_zip"
    result = runner.invoke(cli, ["analyze", "--demo", "--rows", "300", "--set", "swing_lookback=3",
                                "--out", str(out2), "--no-chart", "--zip", "--quiet"])
    assert result.exit_code == 0, result.output
    zips = list(out2.glob("htf_suite_*.zip"))
    assert len(zips) == 1 and zips[0].stat().st_size > 1000


def test_analyze_renders_chart_and_panels(runner, tmp_path):
    out = tmp_path / "bundle_chart"
    result = runner.invoke(cli, ["analyze", "--demo", "--rows", "350", "--set", "swing_lookback=3",
                                "--out", str(out), "--max-bars", "80"])
    assert result.exit_code == 0, result.output
    chart = out / "chart.png"
    assert chart.exists() and chart.stat().st_size > 10_000
    assert chart.read_bytes()[:8] == b"\x89PNG\r\n\x1a\n"
    assert "Backtest Stats" in result.output
    assert "HTF Suite Analysis" in result.output
    assert "Report:" in result.output


def test_analyze_csv_input_and_overrides(runner, tmp_path):
    df = DataLoader.synthetic(n=380, seed=7, symbol="BTCUSDT")
    csv_path = tmp_path / "BTCUSDT_15m.csv"
    DataLoader.save_csv(df, csv_path)
    out = tmp_path / "bundle_csv"
    result = runner.invoke(cli, [
        "analyze", "--csv", str(csv_path), "--htf", "4h", "--confluence", "0.6",
        "--set", "swing_lookback=3", "--set", "cooldown_bars=4", "--set", "dealing_range_lookback=40",
        "--out", str(out), "--no-chart", "--quiet",
    ])
    assert result.exit_code == 0, result.output
    report = json.loads((out / "report.json").read_text(encoding="utf-8"))
    assert report["meta"]["symbol"] == "BTCUSDT"
    assert report["config"]["htf"] == "4h"
    assert report["config"]["confluence_threshold"] == 0.6
    assert report["config"]["swing_lookback"] == 3
    assert report["config"]["cooldown_bars"] == 4
    assert report["summary"]["n_bars"] == 380


def test_analyze_yaml_config(runner, tmp_path):
    cfg_path = tmp_path / "config.yaml"
    cfg_path.write_text(
        "ltf: 15min\nhtf: 4h\nswing_lookback: 3\ndealing_range_lookback: 40\nconfluence_threshold: 0.5\n"
        "cooldown_bars: 2\nverbose: false\n",
        encoding="utf-8",
    )
    out = tmp_path / "bundle_yaml"
    result = runner.invoke(cli, ["analyze", "--config", str(cfg_path), "--demo", "--rows", "300",
                                "--out", str(out), "--no-chart", "--quiet"])
    assert result.exit_code == 0, result.output
    report = json.loads((out / "report.json").read_text(encoding="utf-8"))
    assert report["config"]["confluence_threshold"] == 0.5
    assert report["config"]["cooldown_bars"] == 2


def test_analyze_invalid_inputs_fail_cleanly(runner, tmp_path):
    result = runner.invoke(cli, ["analyze", "--demo", "--rows", "200", "--ltf", "4h", "--htf", "15min",
                                "--out", str(tmp_path / "bad"), "--no-chart", "--quiet"])
    assert result.exit_code != 0
    assert "ltf must be lower than htf" in result.output

    result = runner.invoke(cli, ["analyze", "--csv", str(tmp_path / "missing.csv"), "--no-chart", "--quiet"])
    assert result.exit_code != 0

    result = runner.invoke(cli, ["analyze", "--demo", "--rows", "200", "--set", "confluence_threshold=2.0",
                                "--no-chart", "--quiet"])
    assert result.exit_code != 0
    assert "confluence_threshold" in result.output


def test_grid_command(runner, tmp_path):
    grid_file = tmp_path / "grid.json"
    grid_file.write_text(json.dumps({"cooldown_bars": [2, 4]}), encoding="utf-8")
    config_file = tmp_path / "grid_config.json"
    config_file.write_text(
        json.dumps({"swing_lookback": 3, "dealing_range_lookback": 30, "verbose": False}),
        encoding="utf-8",
    )
    out = tmp_path / "grid_out"
    result = runner.invoke(cli, [
        "grid", "--rows", "320", "--seed", "42", "--config", str(config_file),
        "--grid-file", str(grid_file), "--metric", "net_pnl", "--out", str(out),
    ])
    assert result.exit_code == 0, result.output
    payload = json.loads((out / "grid_results.json").read_text(encoding="utf-8"))
    assert payload["n_combinations"] == 2 and payload["metric"] == "net_pnl"
    assert len(payload["results"]) == 2
    assert payload["results"][0]["score"] >= payload["results"][1]["score"]
    assert (out / "grid_results.csv").exists()
    table = pd.read_csv(out / "grid_results.csv")
    assert len(table) == 2 and "cooldown_bars" in table.columns and "net_pnl" in table.columns
    assert "Best Combination" in result.output


def test_grid_invalid_file(runner, tmp_path):
    bad = tmp_path / "grid.yaml"
    bad.write_text("- just\n- a\n- list\n", encoding="utf-8")
    result = runner.invoke(cli, ["grid", "--rows", "200", "--grid-file", str(bad)])
    assert result.exit_code != 0
    assert "mapping" in result.output


def test_plugins_command(runner):
    result = runner.invoke(cli, ["plugins"])
    assert result.exit_code == 0
    assert "plugins" in result.output.lower() or "registered" in result.output.lower()


def test_fetch_service_requires_url(runner, monkeypatch):
    monkeypatch.delenv("HTF_FETCHER_URL", raising=False)
    result = runner.invoke(cli, ["fetch", "--exchange", "service"])
    assert result.exit_code != 0
    assert "requires --url" in result.output


def test_cli_help_lists_commands(runner):
    result = runner.invoke(cli, ["--help"])
    assert result.exit_code == 0
    for cmd in ("analyze", "serve", "version", "grid", "fetch", "plugins"):
        assert cmd in result.output

