"""FastAPI service for HTF Trading Suite.

Endpoints
---------
``GET  /health``, ``GET /version``, ``GET /symbols``
``POST /analyze``, ``POST /backtest``, ``POST /grid``
``GET  /runs``, ``GET /runs/{id}``, ``DELETE /runs/{id}``
``WS   /stream``
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import os
import platform
import threading
import time
import uuid
from collections import OrderedDict, defaultdict, deque
from datetime import datetime, timezone
from typing import Any, Deque, Dict, List, Optional

from fastapi import FastAPI, HTTPException, Query, Request, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field

from .config import FACTOR_COLUMNS, FACTOR_NAMES, Config
from .data import DataLoader, DataValidationError
from .grid import RANKABLE_METRICS, grid_search
from .native import cpp_version, native_version
from .pipeline import build_payload, run_pipeline
from .utils import infer_symbol_from_path, to_jsonable
from .version import __version__

logger = logging.getLogger("htf_suite.api")

API_START_MONOTONIC = time.monotonic()
API_STARTED_AT = datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")

app = FastAPI(
    title="HTF Trading Suite API",
    description=(
        "Anti-repaint higher-timeframe confluence engine: multi-timeframe merge, "
        "swings, BOS/CHoCH, order blocks, FVGs, liquidity sweeps, premium/discount, "
        "9-factor scoring, signals and ATR backtests."
    ),
    version=__version__,
    contact={"name": "HTF Suite Contributors", "url": "https://github.com/muhamatirham99-collab/htf-suite"},
    license_info={"name": "MIT", "url": "https://opensource.org/licenses/MIT"},
)

_cors_raw = os.environ.get("HTF_CORS_ORIGINS", "*")
_cors_origins = [o.strip() for o in _cors_raw.split(",") if o.strip()] or ["*"]
app.add_middleware(
    CORSMiddleware,
    allow_origins=_cors_origins,
    allow_credentials="*" not in _cors_origins,
    allow_methods=["*"],
    allow_headers=["*"],
)


# --------------------------------------------------------------------------- middleware
_rate_buckets: Dict[str, Deque[float]] = defaultdict(deque)
_rate_lock = threading.Lock()
_RATE_WINDOW_SEC = 60.0
_PUBLIC_PATHS = {"/health", "/docs", "/redoc", "/openapi.json", "/docs/oauth2-redirect"}


@app.middleware("http")
async def security_and_rate_limit(request: Request, call_next):
    path = request.url.path
    if path in _PUBLIC_PATHS:
        return await call_next(request)

    # Optional API-key authentication is enabled by setting HTF_API_KEY.
    api_key = os.environ.get("HTF_API_KEY", "").strip()
    if api_key and request.headers.get("x-api-key", "") != api_key:
        return JSONResponse(status_code=401, content={"detail": "unauthorized", "code": "unauthorized"})

    # Sliding-window rate limit (default 100 requests / minute / client).
    try:
        limit = int(os.environ.get("HTF_RATE_LIMIT", "100"))
    except ValueError:
        limit = 100
    if limit > 0:
        client = request.client.host if request.client else "unknown"
        now = time.monotonic()
        with _rate_lock:
            bucket = _rate_buckets[client]
            while bucket and (now - bucket[0]) > _RATE_WINDOW_SEC:
                bucket.popleft()
            if len(bucket) >= limit:
                retry = max(1, int(_RATE_WINDOW_SEC - (now - bucket[0])) + 1)
                return JSONResponse(
                    status_code=429,
                    content={"detail": "rate limit exceeded", "code": "rate_limited"},
                    headers={"Retry-After": str(retry)},
                )
            bucket.append(now)
    return await call_next(request)


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception):
    error_id = "err_" + uuid.uuid4().hex[:12]
    logger.exception("Unhandled API error %s on %s %s", error_id, request.method, request.url.path)
    return JSONResponse(
        status_code=500,
        content={"detail": f"Internal error: {exc}", "error_id": error_id, "code": "internal_error"},
    )


def _utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


# --------------------------------------------------------------------------- run store
class RunStore:
    """Thread-safe bounded run store, backed by PostgreSQL when configured."""

    def __init__(self, max_runs: int = 500, database_url: Optional[str] = None) -> None:
        self.max_runs = max_runs
        self.database_url = (database_url or "").strip() or None
        self._items: "OrderedDict[str, Dict[str, Any]]" = OrderedDict()
        self._next_id = 1
        self._lock = threading.RLock()
        self._database = None
        if self.database_url:
            try:
                import psycopg

                self._database = psycopg
            except ImportError as exc:
                raise RuntimeError(
                    "DATABASE_URL requires the psycopg API extra: pip install 'htf-suite[api]'"
                ) from exc

    def _db_connect(self):
        if self._database is None:
            raise RuntimeError("PostgreSQL run store is not configured")
        return self._database.connect(self.database_url)

    def add(self, payload: Dict[str, Any], symbol: str) -> Dict[str, Any]:
        with self._lock:
            run_id = payload["run_id"]
            if self.database_url:
                meta = payload.get("meta", {})
                stats = payload.get("stats", {})
                config = payload.get("config", {})
                config_json = json.dumps(config, sort_keys=True, separators=(",", ":"))
                with self._db_connect() as conn:
                    with conn.cursor() as cur:
                        cur.execute(
                            """
                            INSERT INTO runs (
                                symbol, exchange, ltf, htf, config_hash, config_json,
                                status, started_at, finished_at, n_bars, n_signals, n_trades,
                                final_equity, net_pnl, win_rate, profit_factor, max_drawdown,
                                sharpe, sortino, payload_json
                            ) VALUES (
                                %s, %s, %s, %s, %s, %s::jsonb,
                                %s, NOW(), NOW(), %s, %s, %s,
                                %s, %s, %s, %s, %s, %s, %s, %s::jsonb
                            )
                            """,
                            (
                                symbol,
                                meta.get("exchange", "unknown"),
                                meta.get("ltf", config.get("ltf", "15min")),
                                meta.get("htf", config.get("htf", "4h")),
                                hashlib.sha256(config_json.encode()).hexdigest(),
                                config_json,
                                payload.get("status", "completed"),
                                payload.get("summary", {}).get("n_bars"),
                                payload.get("summary", {}).get("n_signals"),
                                stats.get("n_trades"),
                                stats.get("final_equity"),
                                stats.get("net_pnl"),
                                stats.get("win_rate"),
                                stats.get("profit_factor"),
                                stats.get("max_drawdown"),
                                stats.get("sharpe"),
                                stats.get("sortino"),
                                json.dumps(payload, sort_keys=True, separators=(",", ":")),
                            ),
                        )
                record = {
                    "id": self._next_id,
                    "run_uuid": run_id,
                    "symbol": symbol,
                    "status": payload.get("status", "completed"),
                    "net_pnl": stats.get("net_pnl", 0.0),
                    "win_rate": stats.get("win_rate", 0.0),
                    "started_at": _utc_now(),
                    "payload": payload,
                }
                self._next_id += 1
                return record
            record = {
                "id": self._next_id,
                "run_uuid": run_id,
                "symbol": symbol,
                "status": payload.get("status", "completed"),
                "net_pnl": payload.get("stats", {}).get("net_pnl", 0.0),
                "win_rate": payload.get("stats", {}).get("win_rate", 0.0),
                "started_at": _utc_now(),
                "payload": payload,
            }
            self._next_id += 1
            self._items[run_id] = record
            while len(self._items) > self.max_runs:
                self._items.popitem(last=False)
            return record

    def list(self, *, symbol: Optional[str] = None, status: Optional[str] = None, limit: int = 20) -> Dict[str, Any]:
        with self._lock:
            if self.database_url:
                clauses: List[str] = []
                params: List[Any] = []
                if symbol:
                    clauses.append("symbol ILIKE %s")
                    params.append(symbol)
                if status:
                    clauses.append("status = %s")
                    params.append(status)
                where = (" WHERE " + " AND ".join(clauses)) if clauses else ""
                params.extend([limit])
                with self._db_connect() as conn:
                    with conn.cursor() as cur:
                        cur.execute("SELECT COUNT(*) FROM runs" + where, tuple(params[:-1]))
                        total = cur.fetchone()[0]
                        cur.execute(
                            """
                            SELECT id, payload_json, symbol, status, net_pnl, win_rate, started_at
                            FROM runs
                            """ + where + """
                            ORDER BY started_at DESC
                            LIMIT %s
                            """,
                            tuple(params),
                        )
                        rows = cur.fetchall()
                        records = []
                        for row_id, payload_json, row_symbol, row_status, net_pnl, win_rate, started_at in rows:
                            payload = payload_json if isinstance(payload_json, dict) else json.loads(payload_json)
                            records.append({
                                "id": row_id,
                                "run_uuid": payload.get("run_id"),
                                "symbol": row_symbol,
                                "status": row_status,
                                "net_pnl": net_pnl or 0.0,
                                "win_rate": win_rate or 0.0,
                                "started_at": started_at.isoformat().replace("+00:00", "Z"),
                            })
                return {"runs": to_jsonable(records), "total": total}
            records = list(reversed(self._items.values()))
            if symbol:
                records = [r for r in records if str(r["symbol"]).upper() == symbol.upper()]
            if status:
                records = [r for r in records if r["status"] == status]
            total = len(records)
            rows = [
                {
                    "id": r["id"], "run_uuid": r["run_uuid"], "symbol": r["symbol"], "status": r["status"],
                    "net_pnl": r["net_pnl"], "win_rate": r["win_rate"], "started_at": r["started_at"],
                }
                for r in records[:limit]
            ]
            return {"runs": to_jsonable(rows), "total": total}

    def get(self, run_uuid: str) -> Optional[Dict[str, Any]]:
        with self._lock:
            if self.database_url:
                with self._db_connect() as conn:
                    with conn.cursor() as cur:
                        cur.execute(
                            "SELECT payload_json FROM runs WHERE payload_json->>'run_id' = %s",
                            (run_uuid,),
                        )
                        row = cur.fetchone()
                        if not row:
                            return None
                        payload_json = row[0]
                        return payload_json if isinstance(payload_json, dict) else json.loads(payload_json)
            record = self._items.get(run_uuid)
            return record["payload"] if record else None

    def delete(self, run_uuid: str) -> bool:
        with self._lock:
            if self.database_url:
                with self._db_connect() as conn:
                    with conn.cursor() as cur:
                        cur.execute(
                            "DELETE FROM runs WHERE payload_json->>'run_id' = %s",
                            (run_uuid,),
                        )
                        return cur.rowcount > 0
            return self._items.pop(run_uuid, None) is not None

    def clear(self) -> None:
        with self._lock:
            if self.database_url:
                with self._db_connect() as conn:
                    with conn.cursor() as cur:
                        cur.execute("DELETE FROM runs")
                self._next_id = 1
                return
            self._items.clear()
            self._next_id = 1


store = RunStore(database_url=os.environ.get("DATABASE_URL"))
_grid_jobs: "OrderedDict[str, Dict[str, Any]]" = OrderedDict()


# --------------------------------------------------------------------------- schemas
class AnalyzeRequest(BaseModel):
    """Request body for ``POST /analyze``.

    Risk/fee fields are percentages for API friendliness: ``risk_pct=1.0``
    means 1 % of equity, ``fee_pct=0.04`` means 0.04 % per side.
    """

    model_config = ConfigDict(extra="allow", json_schema_extra={
        "example": {
            "csv_path": None, "demo": True, "demo_rows": 4000, "ltf": "15min", "htf": "4h",
            "confluence": 0.55, "risk_pct": 1.0, "fee_pct": 0.04, "slippage_pct": 0.02,
            "initial_equity": 10000, "swing_lookback": 5, "dealing_range_lookback": 80,
            "atr_period": 14, "stop_atr_mult": 1.5, "target_r_mult": 2.0,
            "max_bars_in_trade": 40, "seed": 42,
        }
    })

    csv_path: Optional[str] = None
    demo: bool = True
    demo_rows: int = Field(4000, ge=50, le=200_000)
    symbol: Optional[str] = None
    ltf: str = "15min"
    htf: str = "4h"
    confluence: float = Field(0.55, ge=0.0, le=1.0)
    risk_pct: float = Field(1.0, gt=0.0, le=100.0)
    fee_pct: float = Field(0.04, ge=0.0, le=5.0)
    slippage_pct: float = Field(0.02, ge=0.0, le=5.0)
    initial_equity: float = Field(10_000.0, gt=0.0)
    swing_lookback: int = Field(5, ge=1, le=50)
    dealing_range_lookback: int = Field(80, ge=5, le=2000)
    atr_period: int = Field(14, ge=1, le=500)
    stop_atr_mult: float = Field(1.5, gt=0.0, le=100.0)
    target_r_mult: float = Field(2.0, gt=0.0, le=100.0)
    max_bars_in_trade: int = Field(40, ge=1, le=5000)
    seed: int = 42


class BacktestRequest(BaseModel):
    csv_path: Optional[str] = None
    demo: bool = True
    demo_rows: int = Field(4000, ge=50, le=200_000)
    symbol: Optional[str] = None
    config: Dict[str, Any] = Field(default_factory=dict)


class GridRequest(BaseModel):
    csv_path: Optional[str] = None
    demo: bool = True
    demo_rows: int = Field(4000, ge=50, le=100_000)
    symbol: Optional[str] = None
    grid: Dict[str, List[Any]] = Field(
        default_factory=lambda: {
            "stop_atr_mult": [1.0, 1.5, 2.0],
            "target_r_mult": [2.0, 2.5],
            "confluence_threshold": [0.55, 0.6],
        }
    )
    metric: str = "sharpe"
    config: Dict[str, Any] = Field(default_factory=dict)
    max_results: int = Field(50, ge=1, le=500)
    backend: str = "python"


# --------------------------------------------------------------------------- helpers
def _load_request_data(
    csv_path: Optional[str],
    demo: bool,
    demo_rows: int,
    seed: int,
    symbol: Optional[str] = None,
    freq: str = "15min",
) -> tuple[Any, str]:
    if csv_path:
        try:
            df = DataLoader.load_csv(csv_path, auto_fix=True)
        except FileNotFoundError as exc:
            raise HTTPException(status_code=400, detail=f"invalid_data: {exc}") from exc
        except DataValidationError as exc:
            raise HTTPException(status_code=400, detail=f"invalid_data: {exc}") from exc
        except Exception as exc:
            raise HTTPException(status_code=400, detail=f"invalid_data: {exc}") from exc
        resolved = symbol or infer_symbol_from_path(csv_path)
        return df, resolved
    if not demo:
        raise HTTPException(status_code=400, detail="invalid_data: provide csv_path or set demo=true")
    # Generate demo bars on the requested LTF grid so resampled HTF candle
    # counts and indicator warm-ups match the requested timeframe pair.
    try:
        df = DataLoader.synthetic(n=int(demo_rows), freq=freq, seed=int(seed), symbol=symbol or "SYNTH")
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=f"invalid_config: {exc}") from exc
    return df, symbol or "SYNTH"


def _config_from_analyze(req: AnalyzeRequest) -> Config:
    data: Dict[str, Any] = {
        "ltf": req.ltf,
        "htf": req.htf,
        "swing_lookback": req.swing_lookback,
        "dealing_range_lookback": req.dealing_range_lookback,
        "confluence_threshold": req.confluence,
        "atr_period": req.atr_period,
        "stop_atr_mult": req.stop_atr_mult,
        "target_r_mult": req.target_r_mult,
        "max_bars_in_trade": req.max_bars_in_trade,
        "initial_equity": req.initial_equity,
        "risk_per_trade": req.risk_pct / 100.0,
        "fee_pct": req.fee_pct / 100.0,
        "slippage_pct": req.slippage_pct / 100.0,
        "seed": req.seed,
        "verbose": False,
    }
    extras = dict(req.model_extra or {})
    aliases = {"threshold": "confluence_threshold", "weights": "factor_weights"}
    # Explicit config-style overrides (e.g. risk_per_trade, cooldown_bars) win.
    for key, value in extras.items():
        data[aliases.get(key, key)] = value
    try:
        return Config.from_dict(data)
    except (ValueError, TypeError) as exc:
        raise HTTPException(status_code=400, detail=f"invalid_config: {exc}") from exc


def _merge_config_dict(base: Optional[Dict[str, Any]], overrides: Optional[Dict[str, Any]] = None) -> Config:
    data = base.to_dict() if isinstance(base, Config) else dict(base or {})
    if overrides:
        data.update(overrides)
    data.setdefault("verbose", False)
    try:
        return Config.from_dict(data)
    except (ValueError, TypeError) as exc:
        raise HTTPException(status_code=400, detail=f"invalid_config: {exc}") from exc


# --------------------------------------------------------------------------- basic endpoints
@app.get("/health", tags=["system"])
def health() -> Dict[str, Any]:
    return {
        "status": "ok",
        "version": __version__,
        "uptime_sec": int(max(0.0, time.monotonic() - API_START_MONOTONIC)),
    }


@app.get("/version", tags=["system"])
def version() -> Dict[str, str]:
    return {
        "version": __version__,
        "python": platform.python_version(),
        "rust": native_version() or "unavailable (Python fallback)",
        "cpp": cpp_version() or "unavailable (Python fallback)",
        "go": "1.0.0",
        "service": "htf-suite-api",
    }


@app.get("/symbols", tags=["system"])
def symbols() -> Dict[str, Any]:
    timeframes = ["1m", "5m", "15m", "1h", "4h", "1d"]
    return {
        "symbols": [
            {"symbol": "BTCUSDT", "exchange": "binance", "timeframes": timeframes},
            {"symbol": "ETHUSDT", "exchange": "binance", "timeframes": timeframes},
            {"symbol": "SOLUSDT", "exchange": "binance", "timeframes": timeframes},
            {"symbol": "BNBUSDT", "exchange": "binance", "timeframes": timeframes},
            {"symbol": "BTCUSDT", "exchange": "bybit", "timeframes": timeframes},
            {"symbol": "ETHUSDT", "exchange": "bybit", "timeframes": timeframes},
        ]
    }


# --------------------------------------------------------------------------- analysis endpoints
@app.post("/analyze", tags=["analysis"])
def analyze(req: AnalyzeRequest) -> Dict[str, Any]:
    cfg = _config_from_analyze(req)
    df, symbol = _load_request_data(req.csv_path, req.demo, req.demo_rows, req.seed, req.symbol, freq=cfg.ltf)
    try:
        result = run_pipeline(df, cfg, symbol=symbol)
    except DataValidationError as exc:
        raise HTTPException(status_code=400, detail=f"invalid_data: {exc}") from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=f"invalid_config: {exc}") from exc
    payload = build_payload(result)
    payload["symbol"] = symbol
    store.add(payload, symbol)
    return payload


@app.post("/backtest", tags=["analysis"])
def backtest(req: BacktestRequest) -> Dict[str, Any]:
    cfg = _merge_config_dict(req.config)
    df, symbol = _load_request_data(req.csv_path, req.demo, req.demo_rows, cfg.seed, req.symbol, freq=cfg.ltf)
    result = run_pipeline(df, cfg, symbol=symbol)
    payload = build_payload(result)
    return {
        "meta": payload["meta"],
        "summary": payload["summary"],
        "stats": payload["stats"],
        "trades": payload["trades"],
        "equity_curve": to_jsonable([float(v) for v in result["equity_curve"]]),
        "equity_timestamps": to_jsonable(result["equity_timestamps"]),
    }


@app.post("/grid", tags=["analysis"])
def grid(req: GridRequest) -> Dict[str, Any]:
    base = _merge_config_dict(req.config)
    if req.metric not in RANKABLE_METRICS:
        raise HTTPException(status_code=400, detail=f"invalid_config: unknown metric {req.metric!r}")
    if not req.grid:
        raise HTTPException(status_code=400, detail="invalid_config: grid must not be empty")
    valid_fields = set(Config().to_dict().keys())
    unknown = [k for k in req.grid if k not in valid_fields]
    if unknown:
        raise HTTPException(status_code=400, detail=f"invalid_config: unknown grid parameter(s): {', '.join(unknown)}")
    if req.backend not in {"python", "cpp"}:
        raise HTTPException(status_code=400, detail="invalid_config: backend must be 'python' or 'cpp'")
    df, symbol = _load_request_data(req.csv_path, req.demo, req.demo_rows, base.seed, req.symbol, freq=base.ltf)
    try:
        result = grid_search(
            df, base, req.grid, metric=req.metric, backend=req.backend,
            symbol=symbol, max_results=req.max_results,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=f"invalid_config: {exc}") from exc
    job_id = result.get("job_id", "grid_" + uuid.uuid4().hex[:12])
    _grid_jobs[job_id] = result
    while len(_grid_jobs) > 100:
        _grid_jobs.popitem(last=False)
    return result


# --------------------------------------------------------------------------- run queries
@app.get("/runs", tags=["runs"])
def list_runs(
    symbol: Optional[str] = Query(default=None),
    status: Optional[str] = Query(default=None),
    limit: int = Query(default=20, ge=1, le=100),
) -> Dict[str, Any]:
    return store.list(symbol=symbol, status=status, limit=limit)


@app.get("/runs/{run_uuid}", tags=["runs"])
def get_run(run_uuid: str) -> Dict[str, Any]:
    payload = store.get(run_uuid)
    if payload is None:
        raise HTTPException(status_code=404, detail="run not found")
    return payload


@app.delete("/runs/{run_uuid}", tags=["runs"])
def delete_run(run_uuid: str) -> Dict[str, Any]:
    if not store.delete(run_uuid):
        raise HTTPException(status_code=404, detail="run not found")
    return {"deleted": True}


# --------------------------------------------------------------------------- websocket stream
@app.websocket("/stream")
async def stream(websocket: WebSocket) -> None:
    """Real-time style analysis stream.

    Send ``{"action":"subscribe","symbol":"BTCUSDT","ltf":"15min","htf":"4h"}``.
    The server acknowledges, then emits ``candle_update`` (and ``signal`` when
    one fires) every ``interval`` seconds (default 2, query-less JSON field
    ``interval``). Send ``{"action":"unsubscribe"}`` or disconnect to stop.
    In production the Go gateway can push live Binance/Bybit candles instead.
    """

    await websocket.accept()
    try:
        hello = await websocket.receive_json()
    except WebSocketDisconnect:
        return
    except Exception:
        await websocket.send_json({"type": "error", "detail": "first message must be JSON subscribe"})
        await websocket.close(code=1003)
        return

    if hello.get("action") != "subscribe":
        await websocket.send_json({"type": "error", "detail": "first message must have action='subscribe'"})
        await websocket.close(code=1008)
        return

    symbol = str(hello.get("symbol", "BTCUSDT")).upper()
    exchange = str(hello.get("exchange", "binance"))
    ltf = str(hello.get("ltf", "15min"))
    htf = str(hello.get("htf", "4h"))
    try:
        interval = float(hello.get("interval", os.environ.get("HTF_STREAM_INTERVAL", "2.0")))
        interval = min(max(interval, 0.02), 60.0)
        cfg = Config.from_dict({
            "ltf": ltf, "htf": htf, "swing_lookback": 3, "confluence_threshold": 0.55,
            "verbose": False, "cooldown_bars": 2,
        })
    except Exception as exc:
        await websocket.send_json({"type": "error", "detail": f"invalid subscription: {exc}"})
        await websocket.close(code=1008)
        return

    await websocket.send_json({"type": "subscribed", "symbol": symbol, "exchange": exchange, "ltf": ltf, "htf": htf})
    tick = 0
    base_rows = 700
    try:
        while True:
            try:
                msg = await asyncio.wait_for(websocket.receive_json(), timeout=interval)
                if isinstance(msg, dict) and msg.get("action") in {"unsubscribe", "close"}:
                    break
                if isinstance(msg, dict) and msg.get("action") == "subscribe":
                    symbol = str(msg.get("symbol", symbol)).upper()
                    exchange = str(msg.get("exchange", exchange))
                    base_rows = 700
                    tick = 0
                    await websocket.send_json({"type": "subscribed", "symbol": symbol, "exchange": exchange, "ltf": ltf, "htf": htf})
            except asyncio.TimeoutError:
                pass
            except WebSocketDisconnect:
                break

            tick += 1
            demo = DataLoader.synthetic(n=base_rows + min(tick, 80), freq=ltf, seed=42 + tick, symbol=symbol)
            result = run_pipeline(demo, cfg, include_backtest=False, symbol=symbol)
            row = result["df_signals"].iloc[-1]
            ts = row["timestamp"]
            ts_iso = ts.isoformat().replace("+00:00", "Z") if hasattr(ts, "isoformat") else str(ts)
            score = float(row["score"]) if row["score"] == row["score"] else 0.0
            label = str(row["signal"] or "none")
            update = {
                "type": "candle_update", "symbol": symbol, "exchange": exchange,
                "timestamp": ts_iso, "close": float(row["close"]), "score": score, "signal": label,
            }
            await websocket.send_json(update)
            if label in {"long", "short"}:
                factors = {name: float(row[FACTOR_COLUMNS[name]]) for name in FACTOR_NAMES}
                await websocket.send_json({
                    "type": "signal", "symbol": symbol, "timestamp": ts_iso, "direction": label,
                    "score": score, "factors": factors,
                })
    except WebSocketDisconnect:
        return
    except Exception as exc:  # pragma: no cover - network dependent
        logger.debug("stream closed: %s", exc)
        try:
            await websocket.close(code=1011)
        except Exception:
            pass
        return

    try:
        await websocket.close()
    except Exception:
        pass


# Convenience for ASGI servers and tests
def create_app() -> FastAPI:
    return app


__all__ = ["app", "create_app", "store", "RunStore", "AnalyzeRequest", "BacktestRequest", "GridRequest"]
