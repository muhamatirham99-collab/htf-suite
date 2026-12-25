'use client';

import type { ChangeEvent } from 'react';
import type { DashboardSettings, Exchange, Timeframe } from '@/lib/types';

export const SYMBOLS = ['BTCUSDT', 'ETHUSDT', 'SOLUSDT', 'BNBUSDT'] as const;
export const EXCHANGES: Exchange[] = ['binance', 'bybit'];
export const LTF_OPTIONS: Timeframe[] = ['5min', '15min', '1h'];
export const HTF_OPTIONS: Timeframe[] = ['1h', '4h', '1d'];
export const ROW_OPTIONS = [1000, 2000, 4000] as const;

export interface SymbolSelectorProps {
  settings: DashboardSettings;
  onChange: (patch: Partial<DashboardSettings>) => void;
  onRun: () => void;
  onToggleLive: () => void;
  loading?: boolean;
  live?: boolean;
}

export default function SymbolSelector({
  settings,
  onChange,
  onRun,
  onToggleLive,
  loading = false,
  live = false,
}: SymbolSelectorProps) {
  const handleSelect =
    (key: 'symbol' | 'exchange' | 'ltf' | 'htf') => (event: ChangeEvent<HTMLSelectElement>) => {
      onChange({ [key]: event.target.value } as Partial<DashboardSettings>);
    };

  return (
    <section className="card p-4" data-testid="symbol-selector" aria-label="Analysis controls">
      <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 xl:grid-cols-7">
        <label className="flex flex-col gap-1 text-xs">
          <span className="label">Symbol</span>
          <select
            aria-label="Symbol"
            className="field font-mono"
            value={settings.symbol}
            onChange={handleSelect('symbol')}
            disabled={loading}
          >
            {SYMBOLS.map((symbol) => (
              <option key={symbol} value={symbol}>
                {symbol}
              </option>
            ))}
          </select>
        </label>

        <label className="flex flex-col gap-1 text-xs">
          <span className="label">Exchange</span>
          <select
            aria-label="Exchange"
            className="field capitalize"
            value={settings.exchange}
            onChange={handleSelect('exchange')}
            disabled={loading}
          >
            {EXCHANGES.map((exchange) => (
              <option key={exchange} value={exchange}>
                {exchange}
              </option>
            ))}
          </select>
        </label>

        <label className="flex flex-col gap-1 text-xs">
          <span className="label">LTF</span>
          <select
            aria-label="Entry timeframe"
            className="field font-mono"
            value={settings.ltf}
            onChange={handleSelect('ltf')}
            disabled={loading}
          >
            {LTF_OPTIONS.map((ltf) => (
              <option key={ltf} value={ltf}>
                {ltf}
              </option>
            ))}
          </select>
        </label>

        <label className="flex flex-col gap-1 text-xs">
          <span className="label">HTF</span>
          <select
            aria-label="Higher timeframe"
            className="field font-mono"
            value={settings.htf}
            onChange={handleSelect('htf')}
            disabled={loading}
          >
            {HTF_OPTIONS.map((htf) => (
              <option key={htf} value={htf}>
                {htf}
              </option>
            ))}
          </select>
        </label>

        <label className="flex flex-col gap-1 text-xs">
          <span className="label">Bars</span>
          <select
            aria-label="Demo bars"
            className="field font-mono"
            value={settings.rows}
            onChange={(event) => onChange({ rows: Number(event.target.value) })}
            disabled={loading}
          >
            {ROW_OPTIONS.map((rows) => (
              <option key={rows} value={rows}>
                {rows.toLocaleString('en-US')}
              </option>
            ))}
          </select>
        </label>

        <label className="flex flex-col gap-1 text-xs sm:col-span-2">
          <span className="label flex items-center justify-between">
            <span>Confluence threshold</span>
            <span className="font-mono text-sky-300">{settings.confluence.toFixed(2)}</span>
          </span>
          <input
            aria-label="Confluence threshold"
            type="range"
            min={0.3}
            max={0.8}
            step={0.05}
            value={settings.confluence}
            onChange={(event) => onChange({ confluence: Number(event.target.value) })}
            disabled={loading}
            className="h-9 w-full cursor-pointer accent-sky-400"
          />
        </label>
      </div>

      <div className="mt-3 flex flex-wrap items-center gap-2">
        <button type="button" className="btn-primary" onClick={onRun} disabled={loading}>
          {loading ? 'Running analysis…' : 'Run analysis'}
        </button>
        <button type="button" className="btn-ghost" onClick={onToggleLive}>
          {live ? 'Stop live stream' : 'Start live stream'}
        </button>
        <span className="ml-auto hidden text-[11px] text-slate-500 sm:block">
          Demo data is deterministic for a given seed; results are anti-repaint safe.
        </span>
      </div>
    </section>
  );
}
