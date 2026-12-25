// Display helpers shared across dashboard components.

export const FACTOR_ORDER = [
  'htf_trend',
  'htf_candle',
  'range_position',
  'liquidity_sweep',
  'fvg',
  'order_block',
  'structure',
  'momentum',
  'volume',
] as const;

export const FACTOR_LABELS: Record<string, string> = {
  htf_trend: 'HTF trend',
  htf_candle: 'HTF candle',
  range_position: 'Premium / discount',
  liquidity_sweep: 'Liquidity sweep',
  fvg: 'Fair value gap',
  order_block: 'Order block',
  structure: 'Structure (BOS/CHoCH)',
  momentum: 'Momentum',
  volume: 'Volume',
};

export const EXIT_REASON_LABELS: Record<string, string> = {
  target: 'Target',
  stop: 'Stop',
  timeout: 'Timeout',
  signal_flip: 'Flip',
  eod: 'End of data',
};

export function isFiniteNumber(value: unknown): value is number {
  return typeof value === 'number' && Number.isFinite(value);
}

/** Plain fixed-decimal number; returns `N/A` for missing or non-finite values. */
export function formatNumber(value: number | null | undefined, digits = 2): string {
  if (!isFiniteNumber(value)) {
    return 'N/A';
  }
  return value.toLocaleString('en-US', {
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  });
}

/** Dollar amount with an explicit sign for PnL values. */
export function formatUsd(value: number | null | undefined, digits = 2): string {
  if (!isFiniteNumber(value)) {
    return 'N/A';
  }
  const sign = value > 0 ? '+' : value < 0 ? '-' : '';
  const amount = Math.abs(value).toLocaleString('en-US', {
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  });
  return `${sign}$${amount}`;
}

/** Format a value already expressed in percent (e.g. `net_pnl_pct = 90.4`). */
export function formatPercent(value: number | null | undefined, digits = 1, signed = false): string {
  if (!isFiniteNumber(value)) {
    return 'N/A';
  }
  const sign = signed && value > 0 ? '+' : '';
  return `${sign}${value.toFixed(digits)}%`;
}

/** Format a fraction (e.g. `win_rate = 0.578`) as a percentage. */
export function formatRatio(value: number | null | undefined, digits = 1): string {
  if (!isFiniteNumber(value)) {
    return 'N/A';
  }
  return `${(value * 100).toFixed(digits)}%`;
}

/** Signed multiple, used for R-multiples. */
export function formatR(value: number | null | undefined, digits = 2): string {
  if (!isFiniteNumber(value)) {
    return 'N/A';
  }
  const sign = value > 0 ? '+' : '';
  return `${sign}${value.toFixed(digits)}R`;
}

/** Profit factor may be `null` in JSON when there are no losing trades. */
export function formatProfitFactor(value: number | null | undefined): string {
  if (value === null || value === undefined) {
    return '∞';
  }
  if (!Number.isFinite(value)) {
    return '∞';
  }
  return value.toFixed(2);
}

/** Compact UTC timestamp such as `01 Jan, 00:00` (falls back to raw text). */
export function formatTime(iso: string | null | undefined): string {
  if (!iso) {
    return '—';
  }
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) {
    return iso;
  }
  const months = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
  const day = String(date.getUTCDate()).padStart(2, '0');
  const month = months[date.getUTCMonth()];
  const hours = String(date.getUTCHours()).padStart(2, '0');
  const minutes = String(date.getUTCMinutes()).padStart(2, '0');
  return `${day} ${month}, ${hours}:${minutes}`;
}

export function exitReasonLabel(reason: string): string {
  return EXIT_REASON_LABELS[reason] ?? reason;
}

export function factorLabel(name: string): string {
  return FACTOR_LABELS[name] ?? name;
}
