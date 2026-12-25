import {
  FACTOR_LABELS,
  FACTOR_ORDER,
  factorLabel,
  formatNumber,
  formatPercent,
  formatRatio,
  formatTime,
  isFiniteNumber,
} from '@/lib/format';
import type { Signal, Summary } from '@/lib/types';

export interface LiveTick {
  close: number;
  score: number;
  signal: string;
  timestamp?: string;
}

export interface ScorePanelProps {
  signal?: Signal | null;
  score?: number | null;
  zone?: string | null;
  positionPct?: number | null;
  factors?: Record<string, number> | null;
  live?: LiveTick | null;
  summary?: Summary | null;
}

const ZONE_STYLES: Record<string, string> = {
  discount: 'border-emerald-400/30 bg-emerald-400/10 text-emerald-300',
  equilibrium: 'border-amber-400/30 bg-amber-400/10 text-amber-300',
  premium: 'border-rose-400/30 bg-rose-400/10 text-rose-300',
};

function clampScore(value: number): number {
  if (!Number.isFinite(value)) {
    return 0;
  }
  return Math.max(-1, Math.min(1, value));
}

function ScoreMeter({ score }: { score: number }) {
  const clamped = clampScore(score);
  const width = Math.abs(clamped) * 50;
  const left = clamped >= 0 ? 50 : 50 - width;
  const tone = clamped >= 0 ? 'bg-emerald-400' : 'bg-rose-400';
  return (
    <div className="mt-2">
      <div className="relative h-2.5 w-full overflow-hidden rounded-full bg-white/5" aria-hidden="true">
        <div className="absolute inset-y-0 left-1/2 w-px bg-white/20" />
        <div
          className={`absolute inset-y-0 rounded-full ${tone}`}
          style={{ left: `${left}%`, width: `${width}%` }}
        />
      </div>
      <div className="mt-1 flex justify-between font-mono text-[10px] text-slate-500">
        <span>-1.0</span>
        <span>0</span>
        <span>+1.0</span>
      </div>
    </div>
  );
}

function FactorBar({ name, value }: { name: string; value: number }) {
  const clamped = clampScore(Number.isFinite(value) ? value : 0);
  const width = Math.abs(clamped) * 50;
  const left = clamped >= 0 ? 50 : 50 - width;
  const tone = clamped > 0 ? 'bg-emerald-400' : clamped < 0 ? 'bg-rose-400' : 'bg-slate-600';
  const sign = clamped > 0 ? '+' : '';
  return (
    <li className="grid grid-cols-[132px_1fr_44px] items-center gap-3 text-xs" data-testid="factor-row">
      <span className="truncate text-slate-400" title={factorLabel(name)}>
        {FACTOR_LABELS[name] ?? name}
      </span>
      <span className="relative block h-1.5 rounded-full bg-white/5">
        <span className="absolute inset-y-0 left-1/2 w-px bg-white/15" />
        <span
          className={`absolute inset-y-0 rounded-full ${tone}`}
          style={{ left: `${left}%`, width: `${width}%` }}
        />
      </span>
      <span
        className={`text-right font-mono ${
          clamped > 0 ? 'text-emerald-300' : clamped < 0 ? 'text-rose-300' : 'text-slate-500'
        }`}
      >
        {sign}
        {clamped.toFixed(0)}
      </span>
    </li>
  );
}

export default function ScorePanel({
  signal,
  score,
  zone,
  positionPct,
  factors,
  live,
  summary,
}: ScorePanelProps) {
  const direction = signal?.direction ?? null;
  const effectiveScore = live?.score ?? score ?? signal?.score ?? 0;
  const factorMap = factors ?? signal?.factors ?? {};
  const zoneKey = (zone || '').toLowerCase();
  const zoneClass = ZONE_STYLES[zoneKey] ?? 'border-white/10 bg-white/5 text-slate-300';

  return (
    <section className="card flex h-full flex-col gap-5 p-5" data-testid="score-panel">
      <header className="flex items-start justify-between gap-3">
        <div>
          <p className="label">Signal &amp; confluence</p>
          <h2 className="mt-1 text-base font-semibold text-slate-100">Nine-factor score</h2>
        </div>
        {direction ? (
          <span
            className={`chip ${
              direction === 'long'
                ? 'border-emerald-400/30 bg-emerald-400/10 text-emerald-300'
                : 'border-rose-400/30 bg-rose-400/10 text-rose-300'
            }`}
            data-testid="signal-badge"
          >
            {direction === 'long' ? '▲ Long' : '▼ Short'}
          </span>
        ) : (
          <span className="chip border-white/10 bg-white/5 text-slate-400" data-testid="signal-badge">
            Flat
          </span>
        )}
      </header>

      {live ? (
        <div className="rounded-xl border border-sky-400/20 bg-sky-400/5 p-3 text-xs">
          <div className="flex items-center justify-between">
            <span className="chip border-sky-400/30 bg-sky-400/10 text-sky-300">● Live</span>
            <span className="font-mono text-slate-400">{formatTime(live.timestamp)}</span>
          </div>
          <div className="mt-2 flex items-center justify-between font-mono text-slate-200">
            <span>close {formatNumber(live.close, 2)}</span>
            <span>
              score {live.score >= 0 ? '+' : ''}
              {live.score.toFixed(3)}
            </span>
            <span className="uppercase">{live.signal || 'none'}</span>
          </div>
        </div>
      ) : null}

      <div>
        <div className="flex items-end justify-between">
          <div>
            <p className="label">Latest score</p>
            <p
              className={`font-mono text-2xl font-semibold ${
                effectiveScore >= 0 ? 'text-emerald-300' : 'text-rose-300'
              }`}
              data-testid="latest-score"
            >
              {effectiveScore >= 0 ? '+' : ''}
              {effectiveScore.toFixed(3)}
            </p>
          </div>
          <div className="text-right text-xs text-slate-400">
            {signal ? (
              <>
                <p className="font-mono">{formatTime(signal.timestamp)}</p>
                <p className="mt-0.5 text-slate-500">Signal #{signal.index}</p>
              </>
            ) : (
              <p className="text-slate-500">No confirmed signal yet</p>
            )}
          </div>
        </div>
        <ScoreMeter score={effectiveScore} />
      </div>

      <div>
        <div className="flex items-center justify-between">
          <p className="label">Factor breakdown</p>
          <span className="text-[10px] uppercase tracking-widest text-slate-600">latest signal</span>
        </div>
        <ul className="mt-2 space-y-1.5">
          {FACTOR_ORDER.map((name) => (
            <FactorBar key={name} name={name} value={Number(factorMap[name] ?? 0)} />
          ))}
        </ul>
      </div>

      <div className="grid grid-cols-2 gap-2 border-t border-white/5 pt-4 text-xs">
        <div className="rounded-lg bg-white/5 p-2.5">
          <p className="label">Dealing range</p>
          <p className="mt-1 flex items-center justify-between gap-2">
            <span className={`chip ${zoneClass}`} data-testid="zone-badge">
              {zoneKey || 'n/a'}
            </span>
            <span className="font-mono text-slate-300">
              {isFiniteNumber(positionPct) ? formatRatio(positionPct, 0) : '—'}
            </span>
          </p>
        </div>
        <div className="rounded-lg bg-white/5 p-2.5">
          <p className="label">Signals</p>
          <p className="mt-1.5 font-mono text-slate-200" data-testid="signal-counts">
            {summary ? `${summary.n_long_signals}L / ${summary.n_short_signals}S` : '—'}
          </p>
          <p className="mt-0.5 text-[11px] text-slate-500">
            {summary ? `${formatPercent((summary.n_signals / Math.max(summary.n_bars, 1)) * 100, 2)} of bars` : ''}
          </p>
        </div>
      </div>

      {summary ? (
        <dl className="grid grid-cols-3 gap-2 border-t border-white/5 pt-4 text-center text-[11px]">
          {[
            ['Structure', summary.n_structure_events],
            ['Order blocks', summary.n_order_blocks],
            ['FVGs', summary.n_fvgs],
            ['Liquidity', summary.n_liquidity_levels],
            ['Sweeps', summary.n_sweeps],
            ['Swings', summary.n_swings],
          ].map(([label, value]) => (
            <div key={String(label)} className="rounded-lg bg-white/5 px-1 py-2">
              <dt className="text-slate-500">{label}</dt>
              <dd className="mt-0.5 font-mono text-sm text-slate-200">{value}</dd>
            </div>
          ))}
        </dl>
      ) : null}
    </section>
  );
}
