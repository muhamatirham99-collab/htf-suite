-- SQL examples index
Portable PostgreSQL schema for persisting HTF Trading Suite runs, signals,
trades, structure events and grid jobs.

Order of application:
  1. `schema.sql` — full schema (tables, constraints, indexes, `v_run_summary`).
     This is the authoritative baseline.
  2. `migrations/001_init.sql` — byte-identical baseline migration for tools
     that apply numbered files (do not run after `schema.sql`; it is idempotent
     if you do).
  3. `migrations/002_add_run_metadata.sql` — adds run provenance
     (`engine`, `tags`, `notes`), `grid_jobs.backend`, `v_latest_signals`
     and `v_trade_ledger`.
  4. `migrations/003_add_run_payload.sql` — adds durable API payload storage
     for PostgreSQL-backed run history.
  5. `seeds/sample.sql` — optional demo rows matching the 4,000-bar seed-42
     run. Requires step 3 (uses the `engine` column).

```bash
createdb htf_suite
psql "$DATABASE_URL" -f sql/schema.sql
psql "$DATABASE_URL" -f sql/migrations/002_add_run_metadata.sql
psql "$DATABASE_URL" -f sql/migrations/003_add_run_payload.sql
psql "$DATABASE_URL" -f sql/seeds/sample.sql
psql "$DATABASE_URL" -c "select symbol, status, net_pnl, win_rate, sharpe from v_run_summary;"
```

Notes
- Requires PostgreSQL 15+ for built-in `gen_random_uuid()`.
- Set `DATABASE_URL` on the FastAPI service to persist run history in PostgreSQL;
  without it, the API keeps run history in memory.
- Numeric metrics are `DOUBLE PRECISION` matching the JSON payloads emitted
  by `htf analyze`.
