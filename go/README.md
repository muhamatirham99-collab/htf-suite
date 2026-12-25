# HTF Fetcher — Go OHLCV Gateway

Dependency-free (standard library only) data gateway for the HTF Trading Suite.
It wraps the public Binance and Bybit REST APIs behind a small, stable HTTP
surface with retries, exponential backoff, response caching and an SSE stream.

## Quick start

```bash
cd go
go test ./...
go run . --addr :8080                  # HTTP + SSE service
redis-server &                         # optional
go run . --addr :8080 --redis localhost:6379 --cache-ttl 30s

go run . --version
go run . --symbol BTCUSDT --exchange binance --timeframe 15min --limit 2000  # one-shot JSON
```

Point the Python CLI at the gateway:

```bash
htf fetch --exchange service --url http://localhost:8080 --symbol BTCUSDT --timeframe 15min --limit 2000 --out data/BTCUSDT_15m.csv
```

## Endpoints

| Method | Path | Description |
| --- | --- | --- |
| GET | `/health` | Liveness: `{"status":"ok","service":"htf-fetcher","version":"1.0.0",...}` |
| GET | `/ohlcv?symbol=&exchange=&timeframe=&limit=` | Candles in ascending time order. `exchange` ∈ `binance` (default), `bybit`. `limit` clamped to `10000`. Response: `{"exchange","symbol","timeframe","count","candles":[{"timestamp","open","high","low","close","volume"}]}`. `timestamp` is RFC 3339 UTC. |
| GET | `/symbols?exchange=` | Tradable symbols sorted alphabetically: `{"exchange","count","symbols":[...]}` |
| GET | `/stream?symbol=&exchange=&timeframe=&interval=` | Server-Sent Events. Pushes `event: candle` with the latest candle on each tick (`interval` like `5s`, `1m`, default `5s`, clamped 1–60s). Errors are sent as `event: error`. |

Read-through caching is enabled when `--redis` / `HTF_REDIS_ADDR` is set. Keys
look like `htf:ohlcv:<exchange>:<symbol>:<timeframe>:<limit>` with a TTL of
`--cache-ttl` (default `30s`). Responses carry `X-Cache: HIT|MISS`.

## Configuration

| Flag | Env | Default | Notes |
| --- | --- | --- | --- |
| `--addr` | `HTF_GO_ADDR` | `:8080` | Listen address |
| `--redis` | `HTF_REDIS_ADDR` | empty | Enable cache when set |
| `--redis-password` | `HTF_REDIS_PASSWORD` | empty | Optional `AUTH` |
| `--cache-ttl` | — | `30s` | Cache TTL |
| `--exchange` `--symbol` `--timeframe` `--limit` | — | — | One-shot fetch mode |

## Design

* **Stdlib only** — no `go.sum`, no vendored dependencies; builds with Go ≥ 1.21.
* **Timeframes** — suite names (`15min`, `1h`, `4h`, `1d`, `1w`) are mapped to
  Binance (`15m`, `1h`, `4h`, `1d`, `1w`) and Bybit (`15`, `60`, `240`, `D`, `W`).
* **Pagination** — Binance `/api/v3/klines` and Bybit `/v5/market/kline` are
  walked backwards with `endTime`/`end` until `limit` candles are collected
  (1000 per page max), then sorted ascending and de-duplicated.
* **Resilience** — `MaxRetries` (3) with exponential backoff on network errors,
  HTTP 429 and 5xx; 4xx responses fail fast.
* **Cache** — `internal/store/redis.go` implements a minimal RESP2 client
  (`AUTH`, `GET`, `SET ... PX`) over `net.Dial`; no external Redis library.

## Layout

| Path | Purpose |
| --- | --- |
| `main.go` | Flags, service mode, one-shot fetch mode, graceful shutdown |
| `internal/fetcher/fetcher.go` | Types, timeframe mapping, retrying HTTP helper, normalisation |
| `internal/fetcher/binance.go` | Binance klines + exchange info |
| `internal/fetcher/bybit.go` | Bybit klines + instruments info |
| `internal/api/server.go` | `Server`, middleware (CORS, panic recovery), JSON helpers |
| `internal/api/handlers.go` | `/ohlcv`, `/symbols`, `/stream` (SSE), `/health` |
| `internal/store/redis.go` | Minimal RESP2 cache client |

## Tests

`go test ./...` covers interval mapping, flexible number parsing, Binance and
Bybit pagination/ordering against `httptest` stubs, retry behaviour, the cache
read-through path, validation errors, the SSE stream and the RESP client
(including `AUTH`).

## License

Apache-2.0 (native components; the Python core is MIT).
