# HTF Trading Suite — Web Dashboard

Next.js 14 (App Router) + TypeScript + Tailwind CSS + `lightweight-charts`
front end for the HTF Trading Suite. It renders an anti-repaint candlestick
chart with signal and trade markers, the nine-factor confluence breakdown,
performance stat cards, a live stream banner and the trade log.

![HTF Trading Suite — engine output chart](../docs/assets/chart.png)

## Quick start

```bash
# 1) Start the FastAPI service (from the repository root)
PYTHONPATH=python python -m htf_suite serve --port 8000

# 2) Start the dashboard
cd web
npm install
npm run dev          # http://localhost:3000
```

The browser calls `/api/proxy/*` on the Next.js server, which forwards to
`HTF_API_URL` (default `http://localhost:8000`). No CORS setup is required for
the default flow, and `HTF_API_KEY` is attached server-side if configured.

## Scripts

| Command | Description |
| --- | --- |
| `npm run dev` | Development server on port 3000 |
| `npm run build` | Production build (`output: 'standalone'`) |
| `npm run start` | Serve the production build |
| `npm run typecheck` | `tsc --noEmit` |
| `npm test` | Jest + Testing Library component tests (jsdom) |

## Environment

| Variable | Scope | Default | Purpose |
| --- | --- | --- | --- |
| `HTF_API_URL` | server | `http://localhost:8000` | Upstream FastAPI base URL used by `/api/proxy/[...path]` |
| `HTF_API_KEY` | server | — | Optional `x-api-key` header injected by the proxy |
| `NEXT_PUBLIC_API_BASE` | browser | `/api/proxy` | Where the typed fetch client sends requests |
| `NEXT_PUBLIC_API_URL` | browser | `http://localhost:8000` | Used to derive the WebSocket URL |
| `NEXT_PUBLIC_WS_URL` | browser | derived | Explicit WebSocket URL (e.g. `wss://host/stream`) |

## Features

* **Bento dashboard** — hero header with live status, controls bar
  (symbol, exchange, LTF/HTF, demo bars, confluence threshold), stat cards.
* **Chart** — `lightweight-charts` candlesticks with long/short signal arrows,
  trade entry circles and R-multiple exit squares. Signals are confirmed at bar
  close, so markers never move after the fact.
* **Score panel** — latest signal badge, score meter (`-1 … +1`), nine factor
  bars in canonical order, dealing-range zone and engine counts.
* **Trade log** — most recent trades first: side, entry/exit time & price,
  R-multiple, PnL ($ and %), exit reason and bars held.
* **Live stream** — optional WebSocket subscription to the FastAPI `/stream`
  endpoint (`{"action":"subscribe","symbol","ltf","htf","interval"}`), rendering
  `candle_update` ticks in the score panel. The FastAPI stream uses synthetic
  ticks; in production wire the Go gateway's live candles through.
* **Resilient states** — loading skeletons, error banner with retry, empty
  states for trades and candles, `N/A` formatting for missing metrics.

## Layout

```
web/
├── app/
│   ├── api/proxy/[...path]/route.ts   # server-side proxy → FastAPI
│   ├── globals.css                    # Tailwind layers + design tokens
│   ├── layout.tsx / page.tsx          # shell + dashboard page
├── components/
│   ├── Chart.tsx                      # lightweight-charts wrapper
│   ├── ScorePanel.tsx                 # confluence gauge + factor bars
│   ├── StatCard.tsx                   # metric card
│   ├── SymbolSelector.tsx             # controls bar
│   └── TradeTable.tsx                 # trade history table
├── lib/
│   ├── api.ts                         # typed client + ApiError
│   ├── format.ts                      # N/A-safe formatters
│   ├── types.ts                       # API payload contracts
│   └── ws.ts                          # WebSocket stream client
├── __tests__/components.test.tsx      # Jest + Testing Library suite
├── jest.config.js / jest.setup.ts     # next/jest, jsdom, ResizeObserver stub
└── package.json                       # no lockfile committed (npm install / CI resolves)
```

## Testing notes

`npm test` runs the component and formatter tests with `next/jest`. The
`lightweight-charts` module is mocked in jsdom, so the chart test asserts the
data mapping, marker placement (signal + entry + exit) and cleanup without a
real canvas. `package-lock.json` is intentionally not committed at this stage; the CI
workflow in [`../ci/workflows/ci.yml`](../ci/workflows/ci.yml) (activate per
[`../ci/README.md`](../ci/README.md)) runs `npm install` (which generates it in
the runner) followed by `npm test` and `npm run build`.

## License

MIT (core dashboard).
