// Shared API contracts for the HTF Trading Suite dashboard.
// Shapes mirror the FastAPI payloads in `python/htf_suite/api.py`.

export type Direction = 'long' | 'short';
export type Exchange = 'binance' | 'bybit';
export type Timeframe = '1m' | '5min' | '15min' | '1h' | '4h' | '1d';

export interface Candle {
  timestamp: string;
  open: number;
  high: number;
  low: number;
  close: number;
  volume: number;
}

export interface Signal {
  index: number;
  timestamp: string;
  direction: Direction;
  score: number;
  factors: Record<string, number>;
}

export interface Trade {
  entry_index: number;
  exit_index: number;
  direction: Direction;
  entry_time: string;
  exit_time: string;
  entry_price: number;
  exit_price: number;
  stop: number;
  target: number;
  pnl: number;
  pnl_pct: number;
  r_multiple: number;
  exit_reason: string;
  bars_held: number;
  size: number;
  fees: number;
}

export interface Stats {
  n_trades: number;
  n_wins: number;
  n_losses: number;
  win_rate: number;
  profit_factor: number | null;
  net_pnl: number;
  net_pnl_pct: number;
  avg_r: number;
  expectancy: number;
  avg_win: number;
  avg_loss: number;
  gross_profit: number;
  gross_loss: number;
  fees_paid: number;
  max_drawdown_pct: number;
  max_drawdown_abs: number;
  sharpe: number;
  sortino: number;
  calmar: number;
  recovery_factor: number;
  final_equity: number;
  initial_equity: number;
  exit_reasons: Record<string, number>;
  avg_bars_held: number;
}

export interface Summary {
  n_bars: number;
  n_htf_bars: number;
  n_swings: number;
  n_signals: number;
  n_long_signals: number;
  n_short_signals: number;
  n_trades: number;
  n_structure_events: number;
  n_order_blocks: number;
  n_fvgs: number;
  n_liquidity_levels: number;
  n_sweeps: number;
  n_active_order_blocks: number;
  n_active_fvgs: number;
  [key: string]: number;
}

export interface DealingRange {
  high: number;
  low: number;
  equilibrium: number;
  position_pct: number;
  zone: string;
}

export interface RunMeta {
  version: string;
  run_id: string;
  symbol: string;
  ltf: string;
  htf: string;
  engine: string;
}

export interface EngineConfig {
  ltf: string;
  htf: string;
  confluence_threshold: number;
  risk_per_trade: number;
  fee_pct: number;
  slippage_pct: number;
  stop_atr_mult: number;
  target_r_mult: number;
  factor_weights: Record<string, number>;
  [key: string]: unknown;
}

export interface AnalyzeRequest {
  csv_path?: string | null;
  demo?: boolean;
  demo_rows?: number;
  symbol?: string | null;
  ltf: string;
  htf: string;
  confluence: number;
  seed?: number;
  risk_pct?: number;
  fee_pct?: number;
  slippage_pct?: number;
}

export interface AnalyzeResponse {
  run_id: string;
  status: string;
  meta: RunMeta;
  config: EngineConfig;
  summary: Summary;
  dealing_range: DealingRange;
  stats: Stats;
  signals: Signal[];
  trades: Trade[];
  candles: Candle[];
  structure_events: Array<Record<string, unknown>>;
  order_blocks: Array<Record<string, unknown>>;
  fvgs: Array<Record<string, unknown>>;
  liquidity_levels: Array<Record<string, unknown>>;
  sweeps: Array<Record<string, unknown>>;
}

export interface GridRow {
  params: Record<string, number | string>;
  score: number | null;
  stats: Stats;
  summary?: Summary;
}

export interface GridResponse {
  job_id: string;
  metric: string;
  backend: string;
  n_combinations: number;
  n_completed: number;
  best: GridRow | null;
  results: GridRow[];
}

export interface RunSummaryRow {
  id: number;
  run_uuid: string;
  symbol: string;
  status: string;
  net_pnl: number;
  win_rate: number;
  started_at: string;
}

export interface HealthResponse {
  status: string;
  version: string;
  uptime_sec: number;
}

export interface SymbolInfo {
  symbol: string;
  exchange: string;
  timeframes: string[];
}

export interface BacktestRequestPayload {
  demo?: boolean;
  demo_rows?: number;
  symbol?: string | null;
  csv_path?: string | null;
  config?: Record<string, unknown>;
}

export interface GridRequestPayload {
  demo?: boolean;
  demo_rows?: number;
  symbol?: string | null;
  csv_path?: string | null;
  grid: Record<string, Array<string | number>>;
  metric: string;
  config?: Record<string, unknown>;
  max_results?: number;
  backend?: 'python' | 'cpp';
}

// ----------------------------------------------------------------- WebSocket stream
export interface StreamSubscribe {
  action: 'subscribe' | 'unsubscribe' | 'close';
  symbol?: string;
  exchange?: string;
  ltf?: string;
  htf?: string;
  interval?: number;
}

export type StreamServerMessage =
  | { type: 'subscribed'; symbol: string; exchange: string; ltf: string; htf: string }
  | {
      type: 'candle_update';
      symbol: string;
      exchange: string;
      timestamp: string;
      close: number;
      score: number;
      signal: string;
    }
  | {
      type: 'signal';
      symbol: string;
      timestamp: string;
      direction: Direction;
      score: number;
      factors: Record<string, number>;
    }
  | { type: 'error'; detail: string };

/** UI-level parameters collected by the controls panel. */
export interface DashboardSettings {
  symbol: string;
  exchange: Exchange;
  ltf: Timeframe;
  htf: Timeframe;
  rows: number;
  confluence: number;
}
