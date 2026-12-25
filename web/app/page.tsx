'use client';

import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import Chart from '@/components/Chart';
import ScorePanel, { type LiveTick } from '@/components/ScorePanel';
import StatCard from '@/components/StatCard';
import SymbolSelector from '@/components/SymbolSelector';
import TradeTable from '@/components/TradeTable';
import { api, buildAnalyzeRequest, formatApiError } from '@/lib/api';
import {
  formatNumber,
  formatPercent,
  formatProfitFactor,
  formatRatio,
  formatR,
  formatUsd,
} from '@/lib/format';
import type { AnalyzeResponse, DashboardSettings } from '@/lib/types';
import { connectStream, type StreamConnection, type StreamStatus } from '@/lib/ws';

const DEFAULT_SETTINGS: DashboardSettings = {
  symbol: 'BTCUSDT',
  exchange: 'binance',
  ltf: '15min',
  htf: '4h',
  rows: 2000,
  confluence: 0.55,
};

const LIVE_STATUS_STYLES: Record<StreamStatus | 'idle', string> = {
  idle: 'border-white/10 bg-white/5 text-slate-400',
  connecting: 'border-amber-400/30 bg-amber-400/10 text-amber-300',
  live: 'border-emerald-400/30 bg-emerald-400/10 text-emerald-300',
  closed: 'border-white/10 bg-white/5 text-slate-400',
  error: 'border-rose-400/30 bg-rose-400/10 text-rose-300',
};

function liveLabel(status: StreamStatus | 'idle'): string {
  switch (status) {
    case 'connecting':
      return 'Connecting…';
    case 'live':
      return 'Live stream';
    case 'error':
      return 'Stream error';
    case 'closed':
      return 'Stream stopped';
    default:
      return 'Offline';
  }
}

export default function DashboardPage() {
  const [settings, setSettings] = useState<DashboardSettings>(DEFAULT_SETTINGS);
  const [result, setResult] = useState<AnalyzeResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [showSignals, setShowSignals] = useState(true);
  const [showTrades, setShowTrades] = useState(true);
  const [liveTick, setLiveTick] = useState<LiveTick | null>(null);
  const [liveStatus, setLiveStatus] = useState<StreamStatus | 'idle'>('idle');
  const streamRef = useRef<StreamConnection | null>(null);

  const runAnalysis = useCallback(async (current: DashboardSettings) => {
    setLoading(true);
    setError(null);
    try {
      const payload = await api.analyze(buildAnalyzeRequest(current));
      setResult(payload);
    } catch (err) {
      setError(formatApiError(err));
    } finally {
      setLoading(false);
    }
  }, []);

  // Initial demo analysis so the dashboard is populated on first paint.
  useEffect(() => {
    void runAnalysis(DEFAULT_SETTINGS);
    return () => {
      streamRef.current?.close();
      streamRef.current = null;
    };
  }, [runAnalysis]);

  const stopStream = useCallback(() => {
    streamRef.current?.close();
    streamRef.current = null;
    setLiveStatus('closed');
  }, []);

  const toggleLive = useCallback(() => {
    if (streamRef.current) {
      stopStream();
      return;
    }
    const connection = connectStream(
      {
        symbol: settings.symbol,
        exchange: settings.exchange,
        ltf: settings.ltf,
        htf: settings.htf,
        interval: 2,
      },
      {
        onStatus: (status) => {
          setLiveStatus(status);
          if (status === 'closed' || status === 'error') {
            streamRef.current = null;
          }
        },
        onMessage: (message) => {
          if (message.type === 'candle_update') {
            setLiveTick({
              close: message.close,
              score: message.score,
              signal: message.signal,
              timestamp: message.timestamp,
            });
          }
        },
      },
    );
    streamRef.current = connection;
  }, [settings, stopStream]);

  const handlePatch = useCallback((patch: Partial<DashboardSettings>) => {
    setSettings((previous) => {
      const next = { ...previous, ...patch };
      // Keep ltf strictly lower than htf.
      if (next.ltf === '1h' && next.htf === '1h') {
        next.htf = '4h';
      }
      return next;
    });
  }, []);

  const handleRun = useCallback(() => {
    if (streamRef.current) {
      stopStream();
    }
    void runAnalysis(settings);
  }, [runAnalysis, settings, stopStream]);

  const stats = result?.stats ?? null;
  const summary = result?.summary ?? null;
  const candles = result?.candles ?? [];
  const signals = result?.signals ?? [];
  const trades = result?.trades ?? [];
  const latestSignal = signals.length > 0 ? signals[signals.length - 1] : null;
  const liveActive = liveStatus === 'live' || liveStatus === 'connecting';

  const statCards = useMemo(() => {
    if (!stats) {
      return [];
    }
    return [
      {
        label: 'Net P&L',
        value: formatUsd(stats.net_pnl, 2),
        hint: `${formatPercent(stats.net_pnl_pct, 2, true)} on ${formatUsd(stats.initial_equity, 0)}`,
        tone: stats.net_pnl >= 0 ? ('positive' as const) : ('negative' as const),
      },
      {
        label: 'Win rate',
        value: formatRatio(stats.win_rate, 1),
        hint: `${stats.n_wins} wins · ${stats.n_losses} losses`,
        tone: stats.win_rate >= 0.5 ? ('positive' as const) : ('neutral' as const),
      },
      {
        label: 'Profit factor',
        value: formatProfitFactor(stats.profit_factor),
        hint: `Avg win ${formatUsd(stats.avg_win, 0)} · Avg loss ${formatUsd(-Math.abs(stats.avg_loss), 0)}`,
        tone:
          stats.profit_factor === null || stats.profit_factor >= 1
            ? ('positive' as const)
            : ('negative' as const),
      },
      {
        label: 'Max drawdown',
        value: formatPercent(stats.max_drawdown_pct, 2),
        hint: `Peak-to-trough ${formatUsd(-Math.abs(stats.max_drawdown_abs), 0)}`,
        tone: 'negative' as const,
      },
      {
        label: 'Sharpe (annualised)',
        value: formatNumber(stats.sharpe, 2),
        hint: `Sortino ${formatNumber(stats.sortino, 2)} · Calmar ${formatNumber(stats.calmar, 2)}`,
        tone: stats.sharpe > 0 ? ('accent' as const) : ('neutral' as const),
      },
      {
        label: 'Closed trades',
        value: stats.n_trades.toLocaleString('en-US'),
        hint: `Avg ${formatR(stats.avg_r, 2)} · ${formatNumber(stats.avg_bars_held, 1)} bars held`,
        tone: 'neutral' as const,
      },
    ];
  }, [stats]);

  return (
    <div className="mx-auto flex min-h-screen w-full max-w-[1440px] flex-col gap-5 px-4 py-6 sm:px-6 lg:px-8">
      <header className="flex flex-wrap items-start justify-between gap-4">
        <div className="flex items-center gap-3">
          <div className="flex h-11 w-11 items-center justify-center rounded-2xl bg-gradient-to-br from-sky-400 to-indigo-500 font-mono text-sm font-black text-ink-950 shadow-glow">
            HTF
          </div>
          <div>
            <h1 className="text-xl font-bold tracking-tight text-slate-50">HTF Trading Suite</h1>
            <p className="text-xs text-slate-400">
              Anti-repaint multi-timeframe confluence engine · nine-factor scoring · ATR backtests
            </p>
          </div>
        </div>
        <div className="flex items-center gap-2">
          <span className={`chip ${LIVE_STATUS_STYLES[liveStatus]}`} data-testid="live-status">
            <span
              className={`inline-block h-1.5 w-1.5 rounded-full ${
                liveStatus === 'live' ? 'animate-pulse bg-emerald-400' : 'bg-current opacity-60'
              }`}
            />
            {liveLabel(liveStatus)}
          </span>
          <span className="chip border-sky-400/20 bg-sky-400/5 font-mono text-sky-300">
            v{result?.meta.version ?? '1.0.0'}
          </span>
        </div>
      </header>

      <SymbolSelector
        settings={settings}
        onChange={handlePatch}
        onRun={handleRun}
        onToggleLive={toggleLive}
        loading={loading}
        live={liveActive}
      />

      {error ? (
        <div
          role="alert"
          className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-rose-400/30 bg-rose-400/10 px-4 py-3 text-sm text-rose-200"
        >
          <span>
            <strong className="font-semibold">Analysis failed:</strong> {error}
          </span>
          <button type="button" className="btn-ghost !px-2.5 !py-1 text-xs" onClick={handleRun} disabled={loading}>
            Retry
          </button>
        </div>
      ) : null}

      {loading && !result ? (
        <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3" aria-live="polite">
          {Array.from({ length: 6 }).map((_, index) => (
            <div key={index} className="card h-[92px] animate-pulse p-4">
              <div className="h-2.5 w-20 rounded bg-white/10" />
              <div className="mt-4 h-5 w-28 rounded bg-white/10" />
            </div>
          ))}
        </div>
      ) : null}

      {result && stats ? (
        <>
          <section className="grid gap-3 sm:grid-cols-2 xl:grid-cols-6" aria-label="Performance summary">
            {statCards.map((card) => (
              <StatCard
                key={card.label}
                label={card.label}
                value={card.value}
                hint={card.hint}
                tone={card.tone}
              />
            ))}
          </section>

          <section className="grid gap-4 xl:grid-cols-[minmax(0,1fr)_400px]">
            <div className="card min-w-0 p-4 sm:p-5">
              <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
                <div>
                  <p className="label">Price action</p>
                  <h2 className="mt-1 text-base font-semibold text-slate-100">
                    <span className="font-mono text-sky-300">{result.meta.symbol}</span>
                    <span className="mx-2 text-slate-600">·</span>
                    <span className="font-mono">
                      {result.meta.ltf} → {result.meta.htf}
                    </span>
                  </h2>
                </div>
                <div className="flex items-center gap-3 text-xs text-slate-400">
                  <label className="flex cursor-pointer items-center gap-1.5">
                    <input
                      type="checkbox"
                      className="h-3.5 w-3.5 accent-sky-400"
                      checked={showSignals}
                      onChange={(event) => setShowSignals(event.target.checked)}
                    />
                    Signals
                  </label>
                  <label className="flex cursor-pointer items-center gap-1.5">
                    <input
                      type="checkbox"
                      className="h-3.5 w-3.5 accent-sky-400"
                      checked={showTrades}
                      onChange={(event) => setShowTrades(event.target.checked)}
                    />
                    Trades
                  </label>
                  <span className="hidden font-mono text-[11px] text-slate-500 sm:inline">
                    {candles.length.toLocaleString('en-US')} bars
                  </span>
                </div>
              </div>
              <Chart
                candles={candles}
                signals={signals}
                trades={trades}
                showSignals={showSignals}
                showTrades={showTrades}
              />
              <p className="mt-2 text-[11px] text-slate-500">
                Arrows mark confirmed signals at bar close; circles/squares mark trade entries and exits.
                Higher-timeframe candles only become visible after they close (available_at), so past
                signals never repaint.
              </p>
            </div>

            <ScorePanel
              signal={latestSignal}
              score={latestSignal?.score ?? 0}
              zone={result.dealing_range?.zone}
              positionPct={result.dealing_range?.position_pct}
              factors={latestSignal?.factors ?? null}
              live={liveTick}
              summary={summary}
            />
          </section>

          <TradeTable trades={trades} limit={25} />

          <footer className="flex flex-wrap items-center justify-between gap-2 pb-2 text-[11px] text-slate-500">
            <span>
              run <span className="font-mono text-slate-400">{result.run_id}</span> · engine{' '}
              <span className="font-mono text-slate-400">{result.meta.engine}</span> · threshold{' '}
              <span className="font-mono text-slate-400">
                {result.config.confluence_threshold.toFixed(2)}
              </span>
            </span>
            <span>
              Research software only — past performance does not guarantee future results.
            </span>
          </footer>
        </>
      ) : null}

      {!result && !loading ? (
        <section className="card flex flex-col items-center gap-3 p-10 text-center">
          <p className="label">No analysis yet</p>
          <h2 className="text-lg font-semibold text-slate-100">
            Run an analysis to score higher-timeframe confluence
          </h2>
          <p className="max-w-xl text-sm text-slate-400">
            The dashboard calls <code className="rounded bg-white/5 px-1 py-0.5 font-mono text-xs">POST /analyze</code>{' '}
            on the FastAPI service and renders candles, the nine-factor score breakdown, backtest
            statistics and the trade log.
          </p>
          <button type="button" className="btn-primary" onClick={handleRun} disabled={loading}>
            Run demo analysis
          </button>
        </section>
      ) : null}
    </div>
  );
}
