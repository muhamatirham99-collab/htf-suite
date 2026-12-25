import { exitReasonLabel, formatNumber, formatPercent, formatR, formatTime, formatUsd } from '@/lib/format';
import type { Trade } from '@/lib/types';

export interface TradeTableProps {
  trades: Trade[];
  limit?: number;
}

const REASON_STYLES: Record<string, string> = {
  target: 'border-emerald-400/30 bg-emerald-400/10 text-emerald-300',
  stop: 'border-rose-400/30 bg-rose-400/10 text-rose-300',
  timeout: 'border-amber-400/30 bg-amber-400/10 text-amber-300',
  signal_flip: 'border-sky-400/30 bg-sky-400/10 text-sky-300',
  eod: 'border-slate-400/20 bg-slate-400/10 text-slate-300',
};

export default function TradeTable({ trades, limit = 25 }: TradeTableProps) {
  if (!trades || trades.length === 0) {
    return (
      <section className="card p-6 text-sm text-slate-500" data-testid="trade-table-empty">
        No trades were generated for this configuration.
      </section>
    );
  }

  const total = trades.length;
  const rows = trades
    .map((trade, index) => ({ trade, number: index + 1 }))
    .reverse()
    .slice(0, limit);

  return (
    <section className="card overflow-hidden" data-testid="trade-table">
      <header className="flex items-center justify-between border-b border-white/5 px-5 py-4">
        <div>
          <p className="label">Trade history</p>
          <h2 className="mt-1 text-base font-semibold text-slate-100">
            {total} closed trade{total === 1 ? '' : 's'}
          </h2>
        </div>
        <span className="text-xs text-slate-500">latest {rows.length} shown</span>
      </header>
      <div className="overflow-x-auto">
        <table className="w-full min-w-[860px] text-left text-xs">
          <thead>
            <tr className="border-b border-white/5 text-[10px] uppercase tracking-widest text-slate-500">
              <th className="px-4 py-2.5 font-semibold">#</th>
              <th className="px-4 py-2.5 font-semibold">Side</th>
              <th className="px-4 py-2.5 font-semibold">Entry</th>
              <th className="px-4 py-2.5 font-semibold text-right">Price</th>
              <th className="px-4 py-2.5 font-semibold">Exit</th>
              <th className="px-4 py-2.5 font-semibold text-right">Price</th>
              <th className="px-4 py-2.5 font-semibold text-right">R</th>
              <th className="px-4 py-2.5 font-semibold text-right">PnL</th>
              <th className="px-4 py-2.5 font-semibold">Reason</th>
            </tr>
          </thead>
          <tbody>
            {rows.map(({ trade, number }) => {
              const positive = trade.pnl >= 0;
              const reasonClass = REASON_STYLES[trade.exit_reason] ?? 'border-white/10 bg-white/5 text-slate-300';
              return (
                <tr key={`${trade.entry_index}-${trade.exit_index}-${number}`} className="border-b border-white/5 last:border-0 hover:bg-white/[0.03]">
                  <td className="px-4 py-2.5 font-mono text-slate-500">{number}</td>
                  <td className="px-4 py-2.5">
                    <span
                      className={`chip ${
                        trade.direction === 'long'
                          ? 'border-emerald-400/30 bg-emerald-400/10 text-emerald-300'
                          : 'border-rose-400/30 bg-rose-400/10 text-rose-300'
                      }`}
                    >
                      {trade.direction}
                    </span>
                  </td>
                  <td className="whitespace-nowrap px-4 py-2.5 font-mono text-slate-300">{formatTime(trade.entry_time)}</td>
                  <td className="px-4 py-2.5 text-right font-mono text-slate-200">{formatNumber(trade.entry_price, 2)}</td>
                  <td className="whitespace-nowrap px-4 py-2.5 font-mono text-slate-300">{formatTime(trade.exit_time)}</td>
                  <td className="px-4 py-2.5 text-right font-mono text-slate-200">{formatNumber(trade.exit_price, 2)}</td>
                  <td className={`px-4 py-2.5 text-right font-mono ${positive ? 'text-emerald-300' : 'text-rose-300'}`}>
                    {formatR(trade.r_multiple, 2)}
                  </td>
                  <td className={`px-4 py-2.5 text-right font-mono ${positive ? 'text-emerald-300' : 'text-rose-300'}`}>
                    <div>{formatUsd(trade.pnl, 2)}</div>
                    <div className="text-[10px] text-slate-500">{formatPercent(trade.pnl_pct * 100, 2, true)}</div>
                  </td>
                  <td className="px-4 py-2.5">
                    <span className={`chip ${reasonClass}`}>{exitReasonLabel(trade.exit_reason)}</span>
                    <span className="ml-2 font-mono text-[10px] text-slate-500">{trade.bars_held}b</span>
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </section>
  );
}
