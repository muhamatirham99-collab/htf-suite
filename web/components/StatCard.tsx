import type { ReactNode } from 'react';

export type StatTone = 'neutral' | 'positive' | 'negative' | 'accent';

export interface StatCardProps {
  label: string;
  value: ReactNode;
  hint?: string;
  tone?: StatTone;
}

const TONE_CLASSES: Record<StatTone, string> = {
  neutral: 'text-slate-100',
  positive: 'text-emerald-400',
  negative: 'text-rose-400',
  accent: 'text-sky-300',
};

export default function StatCard({ label, value, hint, tone = 'neutral' }: StatCardProps) {
  return (
    <div className="card p-4" data-testid="stat-card">
      <p className="label">{label}</p>
      <p className={`mt-1.5 font-mono text-xl font-semibold tracking-tight ${TONE_CLASSES[tone]}`}>
        {value}
      </p>
      {hint ? <p className="mt-1 text-xs text-slate-500">{hint}</p> : null}
    </div>
  );
}
