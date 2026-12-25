"""FastAPI endpoint tests (analysis, backtest, grid, runs, auth, websocket)."""

from __future__ import annotations

import math
import os

import pytest
from fastapi.testclient import TestClient

from htf_suite.api import app, store
from htf_suite.version import __version__

client = TestClient(app)


@pytest.fixture(autouse=True)
def _clean():
    store.clear()
    yield
    store.clear()


def test_health():
    r = client.get("/health")
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "ok"
    assert body["version"] == __version__
    assert body["uptime_sec"] >= 0


def test_version_and_symbols():
    r = client.get("/version")
    assert r.status_code == 200
    body = r.json()
    for key in ("version", "python", "rust", "cpp", "go", "service"):
        assert key in body and isinstance(body[key], str)
    assert body["version"] == __version__

    r = client.get("/symbols")
    assert r.status_code == 200
    symbols = r.json()["symbols"]
    pairs = {(s["symbol"], s["exchange"]) for s in symbols}
    assert ("BTCUSDT", "binance") in pairs and ("BTCUSDT", "bybit") in pairs
    assert all(s["timeframes"] for s in symbols)


def test_analyze_demo_and_run_lifecycle():
    payload = {
        "demo": True,
        "demo_rows": 400,
        "ltf": "15min",
        "htf": "4h",
        "confluence": 0.55,
        "risk_pct": 1.0,
        "fee_pct": 0.04,
        "slippage_pct": 0.02,
        "initial_equity": 10000,
        "swing_lookback": 3,
        "dealing_range_lookback": 40,
        "atr_period": 14,
        "stop_atr_mult": 1.5,
        "target_r_mult": 2.0,
        "max_bars_in_trade": 30,
        "seed": 42,
    }
    r = client.post("/analyze", json=payload)
    assert r.status_code == 200, r.text
    body = r.json()
    run_id = body["run_id"]
    assert body["status"] == "completed"
    assert body["symbol"] == "SYNTH"
    assert body["meta"]["version"] == __version__
    # Percent fields are translated into fractional config values.
    assert body["config"]["risk_per_trade"] == pytest.approx(0.01)
    assert body["config"]["fee_pct"] == pytest.approx(0.0004)
    assert body["config"]["slippage_pct"] == pytest.approx(0.0002)
    assert body["summary"]["n_bars"] == 400
    assert body["summary"]["n_signals"] == len(body["signals"])
    assert body["stats"]["n_trades"] == len(body["trades"])
    assert body["dealing_range"]["zone"] in {"premium", "equilibrium", "discount"}
    assert set(body["dealing_range"]) == {"high", "low", "equilibrium", "position_pct", "zone"}
    if body["signals"]:
        sig = body["signals"][0]
        assert set(sig["factors"]) == {
            "htf_trend", "htf_candle", "range_position", "liquidity_sweep", "fvg",
            "order_block", "structure", "momentum", "volume",
        }
        assert sig["direction"] in {"long", "short"}
    # Strict JSON: no NaN/Infinity anywhere.
    assert "NaN" not in r.text and "Infinity" not in r.text

    # Runs list includes the new run.
    r = client.get("/runs", params={"limit": 10})
    assert r.status_code == 200
    runs = r.json()
    assert runs["total"] == 1
    row = runs["runs"][0]
    assert row["run_uuid"] == run_id and row["symbol"] == "SYNTH"
    assert row["status"] == "completed"
    assert row["net_pnl"] == pytest.approx(body["stats"]["net_pnl"])

    # Symbol filter.
    assert client.get("/runs", params={"symbol": "BTCUSDT"}).json()["total"] == 0
    assert client.get("/runs", params={"symbol": "synth"}).json()["total"] == 1

    # Get single run.
    r = client.get(f"/runs/{run_id}")
    assert r.status_code == 200 and r.json()["run_id"] == run_id

    # Delete then confirm 404.
    r = client.delete(f"/runs/{run_id}")
    assert r.status_code == 200 and r.json()["deleted"] is True
    assert client.get(f"/runs/{run_id}").status_code == 404
    assert client.delete(f"/runs/{run_id}").status_code == 404


def test_analyze_rejects_invalid_timeframes():
    r = client.post("/analyze", json={"demo": True, "demo_rows": 100, "ltf": "4h", "htf": "15min"})
    assert r.status_code == 400
    assert "ltf must be lower than htf" in r.json()["detail"]


def test_analyze_validation_errors():
    # Unknown threshold range is rejected by pydantic.
    r = client.post("/analyze", json={"demo": True, "demo_rows": 100, "confluence": 1.5})
    assert r.status_code == 422
    # demo=false without csv_path is a clean 400.
    r = client.post("/analyze", json={"demo": False})
    assert r.status_code == 400
    assert "invalid_data" in r.json()["detail"]
    # Missing CSV file -> 400, not 500.
    r = client.post("/analyze", json={"demo": False, "csv_path": "Z:/definitely/missing.csv"})
    assert r.status_code == 400
    assert "invalid_data" in r.json()["detail"]


def test_analyze_accepts_asymmetric_timeframes():
    r = client.post(
        "/analyze",
        json={"demo": True, "demo_rows": 600, "ltf": "5min", "htf": "1h", "swing_lookback": 3,
              "dealing_range_lookback": 40, "cooldown_bars": 3},
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["meta"]["ltf"] == "5min" and body["meta"]["htf"] == "1h"
    assert body["summary"]["n_htf_bars"] == 50


def test_backtest_endpoint():
    r = client.post(
        "/backtest",
        json={
            "demo": True, "demo_rows": 500,
            "config": {"ltf": "15min", "htf": "4h", "swing_lookback": 3, "dealing_range_lookback": 40,
                       "cooldown_bars": 5, "verbose": False, "seed": 42},
        },
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert set(body) == {"meta", "summary", "stats", "trades", "equity_curve", "equity_timestamps"}
    assert len(body["equity_curve"]) == 500
    assert len(body["equity_timestamps"]) == 500
    assert body["stats"]["n_trades"] == len(body["trades"]) == body["summary"]["n_trades"]
    assert all(math.isfinite(v) for v in body["equity_curve"])
    assert "NaN" not in r.text and "Infinity" not in r.text


def test_grid_endpoint_ranks_and_validates():
    r = client.post(
        "/grid",
        json={
            "demo": True, "demo_rows": 350,
            "config": {"ltf": "15min", "htf": "4h", "swing_lookback": 3, "dealing_range_lookback": 30,
                       "verbose": False},
            "grid": {"confluence_threshold": [0.5, 0.6], "cooldown_bars": [5]},
            "metric": "net_pnl",
            "max_results": 10,
            "backend": "python",
        },
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["backend"] == "python"
    assert body["metric"] == "net_pnl"
    assert body["n_combinations"] == 2
    assert len(body["results"]) == 2
    scores = [row["score"] for row in body["results"]]
    assert scores == sorted(scores, reverse=True)
    assert body["best"]["params"] == body["results"][0]["params"]
    assert body["best"]["score"] == pytest.approx(scores[0])
    assert all(set(row["params"]) == {"confluence_threshold", "cooldown_bars"} for row in body["results"])

    # Unknown grid parameter.
    r = client.post("/grid", json={"demo": True, "demo_rows": 200, "grid": {"not_a_field": [1, 2]}})
    assert r.status_code == 400 and "unknown grid parameter" in r.json()["detail"]
    # Unknown metric.
    r = client.post("/grid", json={"demo": True, "demo_rows": 200, "grid": {"cooldown_bars": [5]}, "metric": "magic"})
    assert r.status_code == 400 and "unknown metric" in r.json()["detail"]
    # Empty grid.
    r = client.post("/grid", json={"demo": True, "demo_rows": 200, "grid": {}})
    assert r.status_code == 400
    # Unknown backend.
    r = client.post("/grid", json={"demo": True, "demo_rows": 200, "grid": {"cooldown_bars": [5]}, "backend": "java"})
    assert r.status_code == 400


def test_optional_api_key(monkeypatch):
    monkeypatch.setenv("HTF_API_KEY", "secret-token")
    # Public health endpoint stays open.
    assert client.get("/health").status_code == 200
    assert client.get("/runs").status_code == 401
    assert client.get("/runs", headers={"x-api-key": "wrong"}).status_code == 401
    assert client.get("/runs", headers={"x-api-key": "secret-token"}).status_code == 200


def test_rate_limit_returns_429(monkeypatch):
    monkeypatch.setenv("HTF_RATE_LIMIT", "2")
    from htf_suite import api as api_module

    api_module._rate_buckets.clear()
    assert client.get("/runs").status_code == 200
    assert client.get("/runs").status_code == 200
    r = client.get("/runs")
    assert r.status_code == 429
    assert "Retry-After" in r.headers
    assert r.json()["code"] == "rate_limited"


def test_websocket_stream_publishes_updates():
    with client.websocket_connect("/stream") as ws:
        ws.send_json({"action": "subscribe", "symbol": "BTCUSDT", "ltf": "15min", "htf": "4h", "interval": 0.05})
        ack = ws.receive_json()
        assert ack == {"type": "subscribed", "symbol": "BTCUSDT", "exchange": "binance", "ltf": "15min", "htf": "4h"}
        update = ws.receive_json()
        assert update["type"] == "candle_update"
        assert update["symbol"] == "BTCUSDT"
        assert update["signal"] in {"none", "long", "short"}
        assert -1.0 <= update["score"] <= 1.0
        ws.send_json({"action": "unsubscribe"})


def test_websocket_rejects_bad_first_message():
    with client.websocket_connect("/stream") as ws:
        ws.send_json({"hello": "world"})
        msg = ws.receive_json()
        assert msg["type"] == "error"
