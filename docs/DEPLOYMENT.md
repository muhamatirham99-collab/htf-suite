# Deployment Guide

The repository ships a `docker-compose.yml` with PostgreSQL, the FastAPI
service, the Go gateway, the Next.js dashboard and an optional nginx reverse
proxy. Every image is a multi-stage build with a non-root runtime user where
the base image permits it.

## 1. Docker Compose (recommended for demos and small deployments)

```bash
cp .env.example .env            # optional: edit API key, DB password, ports
docker compose up --build -d
docker compose ps
docker compose logs -f api
```

| Service | Default URL | Notes |
| --- | --- | --- |
| `api` | http://localhost:8000 | FastAPI; `/docs` for Swagger UI; depends on `db` healthcheck. |
| `web` | http://localhost:3000 | Next.js standalone server; proxies `/api/proxy/*` to `api:8000`. |
| `fetcher` | http://localhost:8080 | Go gateway; `/health`, `/ohlcv`, `/symbols`, `/stream`. |
| `db` | internal `db:5432` | PostgreSQL 16; schema applied by an init job/mount. |
| `proxy` (optional profile) | http://localhost:8081 | nginx serving the dashboard/API behind one origin. |

Tear down: `docker compose down` (add `-v` to remove the database volume).

### Environment reference

| Variable | Service | Default | Purpose |
| --- | --- | --- | --- |
| `HTF_API_KEY` | api, web | empty | Enables `x-api-key` auth when non-empty. The web proxy injects it server-side. |
| `HTF_RATE_LIMIT` | api | `100` | Requests/minute/client; `0` disables. |
| `HTF_CORS_ORIGINS` | api | `*` | Comma-separated allowed origins. |
| `HTF_API_URL` | web | `http://api:8000` (Compose) / `http://localhost:8000` | Upstream used by `/api/proxy`. |
| `NEXT_PUBLIC_API_BASE` | web (build/runtime) | `/api/proxy` | Browser-facing API prefix. |
| `NEXT_PUBLIC_API_URL` | web | `http://localhost:8000` | Derives the WebSocket URL for the browser. |
| `NEXT_PUBLIC_WS_URL` | web | derived | Explicit `ws://` or `wss://` stream URL. |
| `HTF_GO_ADDR` | fetcher | `:8080` | Listen address. |
| `HTF_REDIS_ADDR` | fetcher | empty | Enables Redis cache when set. |
| `HTF_REDIS_PASSWORD` | fetcher | empty | Redis `AUTH` password. |
| `POSTGRES_USER` / `POSTGRES_PASSWORD` / `POSTGRES_DB` | db | `htf` / `htf` / `htf_suite` | Local compose credentials. |
| `DATABASE_URL` | api / tools | `postgresql://htf:htf@db:5432/htf_suite` | Schema/seed commands. |

Never reuse the compose defaults in production. Put secrets in a secret
manager or Docker secrets; do not bake them into `NEXT_PUBLIC_*` values.

## 2. Database initialization

```bash
docker compose exec -T db psql -U htf -d htf_suite < sql/schema.sql
docker compose exec -T db psql -U htf -d htf_suite < sql/migrations/002_add_run_metadata.sql
docker compose exec -T db psql -U htf -d htf_suite < sql/migrations/003_add_run_payload.sql
# optional demo rows
docker compose exec -T db psql -U htf -d htf_suite < sql/seeds/sample.sql
docker compose exec db psql -U htf -d htf_suite -c "select symbol,status,net_pnl,sharpe from v_run_summary;"
```

`sql/schema.sql` and `sql/migrations/001_init.sql` are identical; apply one of
them, then migrations `002` and `003`. When `DATABASE_URL` is configured, the
FastAPI run store writes analysis payloads to PostgreSQL. Without it, the API
uses the bounded in-memory store. Compose configures the database URL by default.

## 3. Running without Docker

```bash
# API
pip install -e "python[all]"
HTF_API_KEY=change-me HTF_RATE_LIMIT=120 uvicorn htf_suite.api:app --host 0.0.0.0 --port 8000

# Web (production build)
cd web && npm install && npm run build && npm run start

# Go gateway
cd go && go build -o ../bin/htf-fetcher . && ../bin/htf-fetcher --addr :8080 --redis localhost:6379
```

Use a process supervisor (systemd, Docker restart policies, Kubernetes) to
keep the services running. For multiple API workers, the grid job cache and
rate limiter remain per-process; use shared infrastructure before scaling out.

## 4. Production hardening checklist

- [ ] Set `HTF_API_KEY` to a long random value; terminate TLS at a reverse proxy.
- [ ] Restrict `HTF_CORS_ORIGINS` to the dashboard origin instead of `*`.
- [ ] Keep `HTF_RATE_LIMIT` enabled; add upstream proxy rate limiting too.
- [ ] Run the API as a non-root user and mount only a read-only data volume for CSV paths.
- [ ] Set memory/CPU limits and healthchecks for every container.
- [ ] Configure log aggregation; API unhandled errors carry an `error_id`.
- [ ] Back up PostgreSQL (`pg_dump`) and test restores.
- [ ] Pin image digests and dependency versions for reproducible deploys.
- [ ] Review licenses: MIT for core/web, Apache-2.0 for `rust/`, `cpp/`, `go/`.
- [ ] Remember research-software disclaimers: do not place live orders from
      demo signals without independent validation and risk controls.

## 5. Health checks and observability

* API liveness/readiness: `GET /health` (public).
* Dashboard: `GET /` returns 200; Next.js proxy `/api/proxy/health` forwards.
* Fetcher: `GET /health`.
* PostgreSQL: `pg_isready -U htf -d htf_suite`.
* Logs: JSON/plain uvicorn logs; the Go gateway logs request errors with
  upstream status; Next.js logs proxy failures.

## 6. Scaling notes

| Bottleneck | Approach |
| --- | --- |
| `/analyze` CPU (pandas) | Horizontally scale API replicas behind a load balancer; keep demo rows bounded. |
| Grid searches | Use `backend: cpp` (OpenMP) or run as batch jobs; grid job cache is process-local. |
| Market data calls | Deploy the Go gateway close to exchanges, enable Redis, respect exchange rate limits. |
| Run history | Configure `DATABASE_URL` to persist run history in PostgreSQL. |
| Streaming | Route `/stream` via a WebSocket-capable proxy; replace demo ticks with live gateway ticks. |

## 7. CI/CD

Workflow definitions live in [`../ci/workflows/`](../ci/workflows/) and must be
copied to `.github/workflows/` once to activate (GitHub rejects API writes to
`.github/workflows/` from tokens without **Workflows: Read and write**
permission; see [`../ci/README.md`](../ci/README.md)).

Once active, `ci.yml` builds and tests Python (3.10–3.12), Rust, C++, Go and
the web dashboard on every push and pull request, and validates the SQL files
against a PostgreSQL service container. `release.yml` builds the Python
sdist/wheel on version tags (and manual dispatch) and creates or updates a
GitHub Release from `CHANGELOG.md`; `security.yml` runs dependency review on
pull requests, `pip-audit` and CodeQL for Python. Pin actions to major versions
and enable branch protection requiring CI to pass before merge.

Before activation, run the same commands locally from [`DEVELOPMENT.md`](DEVELOPMENT.md)
or via the root `Makefile`.
