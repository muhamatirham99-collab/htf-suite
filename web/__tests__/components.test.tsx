import { fireEvent, render, screen } from '@testing-library/react';
import Chart, { toChartTime } from '@/components/Chart';
import ScorePanel from '@/components/ScorePanel';
import StatCard from '@/components/StatCard';
import SymbolSelector from '@/components/SymbolSelector';
import TradeTable from '@/components/TradeTable';
import {
  exitReasonLabel,
  formatNumber,
  formatPercent,
  formatProfitFactor,
  formatR,
  formatRatio,
  formatTime,
  formatUsd,
} from '@/lib/format';
import type { Candle, DashboardSettings, Signal, Trade } from '@/lib/types';

// lightweight-charts needs a real canvas/ResizeObserver; mock it for jsdom.
const mockSetData = jest.fn();
const mockSetMarkers = jest.fn();
const mockFitContent = jest.fn();
const mockApplyOptions = jest.fn();
const mockRemove = jest.fn();
const mockCreateChart = jest.fn();
const mockAddCandlestickSeries = jest.fn();

jest.mock('lightweight-charts', () => ({
  createChart: (...args: unknown[]) => mockCreateChart(...args),
  ColorType: { Solid: 'solid' },
  CrosshairMode: { Normal: 0 },
}));

function makeCandle(index: number): Candle {
  const base = 100 + index;
  return {
    timestamp: new Date(Date.UTC(2024, 0, 1, 0, index * 15)).toISOString(),
    open: base,
    high: base + 1,
    low: base - 1,
    close: base + 0.5,
    volume: 10 + index,
  };
}

function makeTrade(index: number, overrides: Partial<Trade> = {}): Trade {
  return {
    entry_index: index * 2,
    exit_index: index * 2 + 3,
    direction: index % 2 === 0 ? 'long' : 'short',
    entry_time: new Date(Date.UTC(2024, 0, 1, 0, index * 15)).toISOString(),
    exit_time: new Date(Date.UTC(2024, 0, 1, 1, index * 15)).toISOString(),
    entry_price: 100 + index,
    exit_price: 101 + index,
    stop: 99 + index,
    target: 103 + index,
    pnl: index % 2 === 0 ? 250 : -100,
    pnl_pct: 0.025,
    r_multiple: index % 2 === 0 ? 2 : -1,
    exit_reason: index % 2 === 0 ? 'target' : 'stop',
    bars_held: 3,
    size: 1,
    fees: 0,
    ...overrides,
  };
}

const SETTINGS: DashboardSettings = {
  symbol: 'BTCUSDT',
  exchange: 'binance',
  ltf: '15min',
  htf: '4h',
  rows: 2000,
  confluence: 0.55,
};

describe('format helpers', () => {
  it('handles missing and non-finite values with N/A', () => {
    expect(formatNumber(undefined)).toBe('N/A');
    expect(formatNumber(Number.NaN)).toBe('N/A');
    expect(formatNumber(1234.5, 2)).toBe('1,234.50');
    expect(formatUsd(null)).toBe('N/A');
    expect(formatUsd(1234.5)).toBe('+$1,234.50');
    expect(formatUsd(-12.3)).toBe('-$12.30');
    expect(formatPercent(-7.834, 2)).toBe('-7.83%');
    expect(formatPercent(12.5, 1, true)).toBe('+12.5%');
    expect(formatRatio(0.5781, 1)).toBe('57.8%');
    expect(formatR(2)).toBe('+2.00R');
    expect(formatR(-1.5, 1)).toBe('-1.5R');
  });

  it('formats infinite profit factor and timestamps', () => {
    expect(formatProfitFactor(null)).toBe('∞');
    expect(formatProfitFactor(Number.POSITIVE_INFINITY)).toBe('∞');
    expect(formatProfitFactor(2.1)).toBe('2.10');
    expect(formatTime('2024-01-01T00:00:00Z')).toBe('01 Jan, 00:00');
    expect(formatTime(null)).toBe('—');
    expect(formatTime('not-a-date')).toBe('not-a-date');
    expect(exitReasonLabel('signal_flip')).toBe('Flip');
    expect(exitReasonLabel('custom')).toBe('custom');
  });
});

describe('StatCard', () => {
  it('renders label, value, hint and tone', () => {
    render(<StatCard label="Net P&L" value="+$903.40" hint="on $10,000" tone="positive" />);
    expect(screen.getByText('Net P&L')).toBeInTheDocument();
    const value = screen.getByText('+$903.40');
    expect(value).toBeInTheDocument();
    expect(value.className).toContain('text-emerald-400');
    expect(screen.getByText('on $10,000')).toBeInTheDocument();
  });
});

describe('ScorePanel', () => {
  const signal: Signal = {
    index: 420,
    timestamp: '2024-01-05T12:00:00Z',
    direction: 'long',
    score: 0.72,
    factors: {
      htf_trend: 1,
      htf_candle: 1,
      range_position: 1,
      liquidity_sweep: 0,
      fvg: 1,
      order_block: 0,
      structure: 1,
      momentum: -1,
      volume: 0,
    },
  };

  it('shows the latest signal, score and nine factor rows', () => {
    render(
      <ScorePanel
        signal={signal}
        score={signal.score}
        zone="discount"
        positionPct={0.31}
        factors={signal.factors}
        summary={{
          n_bars: 2000,
          n_htf_bars: 125,
          n_swings: 200,
          n_signals: 10,
          n_long_signals: 7,
          n_short_signals: 3,
          n_trades: 8,
          n_structure_events: 50,
          n_order_blocks: 40,
          n_fvgs: 100,
          n_liquidity_levels: 30,
          n_sweeps: 12,
          n_active_order_blocks: 5,
          n_active_fvgs: 9,
        }}
      />,
    );
    expect(screen.getByTestId('signal-badge')).toHaveTextContent('Long');
    expect(screen.getByTestId('latest-score')).toHaveTextContent('+0.720');
    expect(screen.getByTestId('zone-badge')).toHaveTextContent('discount');
    expect(screen.getAllByTestId('factor-row')).toHaveLength(9);
    expect(screen.getByText('HTF trend')).toBeInTheDocument();
    expect(screen.getByTestId('signal-counts')).toHaveTextContent('7L / 3S');
  });

  it('renders a flat state without signals', () => {
    render(<ScorePanel signal={null} />);
    expect(screen.getByTestId('signal-badge')).toHaveTextContent('Flat');
    expect(screen.getByText('No confirmed signal yet')).toBeInTheDocument();
    expect(screen.getByTestId('latest-score')).toHaveTextContent('+0.000');
    expect(screen.getAllByTestId('factor-row')).toHaveLength(9);
  });

  it('renders a live tick banner', () => {
    render(
      <ScorePanel
        signal={signal}
        live={{ close: 42150.5, score: 0.412, signal: 'long', timestamp: '2024-01-05T12:15:00Z' }}
      />,
    );
    expect(screen.getByText('● Live')).toBeInTheDocument();
    expect(screen.getByText(/close 42,150\.50/)).toBeInTheDocument();
    expect(screen.getByTestId('latest-score')).toHaveTextContent('+0.412');
  });
});

describe('TradeTable', () => {
  it('shows an empty state when there are no trades', () => {
    render(<TradeTable trades={[]} />);
    expect(screen.getByTestId('trade-table-empty')).toBeInTheDocument();
  });

  it('renders most recent trades first and respects the limit', () => {
    const trades = Array.from({ length: 30 }, (_, index) => makeTrade(index));
    const { container } = render(<TradeTable trades={trades} limit={25} />);
    const rows = container.querySelectorAll('tbody tr');
    expect(rows).toHaveLength(25);
    // Newest trade (index 29, short) is rendered first.
    expect(rows[0].textContent).toContain('short');
    expect(rows[0].textContent).toContain('129.00');
    expect(rows[0].textContent).toContain('-$100.00');
    // Reason chips are humanised.
    expect(screen.getAllByText('Target').length).toBeGreaterThan(0);
    expect(screen.getAllByText('Stop').length).toBeGreaterThan(0);
  });

  it('renders signal flip exits and pnl values', () => {
    const trade = makeTrade(4, {
      direction: 'short',
      exit_reason: 'signal_flip',
      pnl: -37.5,
      r_multiple: -0.5,
    });
    render(<TradeTable trades={[trade]} />);
    expect(screen.getByText('Flip')).toBeInTheDocument();
    expect(screen.getByText('-$37.50')).toBeInTheDocument();
    expect(screen.getByText('-0.50R')).toBeInTheDocument();
  });
});

describe('SymbolSelector', () => {
  it('emits changes and button actions', () => {
    const onChange = jest.fn();
    const onRun = jest.fn();
    const onToggleLive = jest.fn();
    render(
      <SymbolSelector
        settings={SETTINGS}
        onChange={onChange}
        onRun={onRun}
        onToggleLive={onToggleLive}
      />,
    );

    fireEvent.change(screen.getByLabelText('Symbol'), { target: { value: 'ETHUSDT' } });
    expect(onChange).toHaveBeenCalledWith({ symbol: 'ETHUSDT' });

    fireEvent.change(screen.getByLabelText('Exchange'), { target: { value: 'bybit' } });
    expect(onChange).toHaveBeenCalledWith({ exchange: 'bybit' });

    fireEvent.change(screen.getByLabelText('Demo bars'), { target: { value: '4000' } });
    expect(onChange).toHaveBeenCalledWith({ rows: 4000 });

    fireEvent.change(screen.getByLabelText('Confluence threshold'), { target: { value: '0.6' } });
    expect(onChange).toHaveBeenCalledWith({ confluence: 0.6 });

    fireEvent.click(screen.getByRole('button', { name: 'Run analysis' }));
    expect(onRun).toHaveBeenCalledTimes(1);

    fireEvent.click(screen.getByRole('button', { name: 'Start live stream' }));
    expect(onToggleLive).toHaveBeenCalledTimes(1);
  });

  it('shows loading and live states', () => {
    render(
      <SymbolSelector
        settings={SETTINGS}
        onChange={jest.fn()}
        onRun={jest.fn()}
        onToggleLive={jest.fn()}
        loading
        live
      />,
    );
    expect(screen.getByRole('button', { name: 'Running analysis…' })).toBeDisabled();
    expect(screen.getByRole('button', { name: 'Stop live stream' })).toBeInTheDocument();
  });
});

describe('Chart', () => {
  beforeEach(() => {
    jest.clearAllMocks();
    mockCreateChart.mockReturnValue({
      addCandlestickSeries: mockAddCandlestickSeries,
      applyOptions: mockApplyOptions,
      remove: mockRemove,
      timeScale: () => ({ fitContent: mockFitContent }),
    });
    mockAddCandlestickSeries.mockReturnValue({
      setData: mockSetData,
      setMarkers: mockSetMarkers,
    });
  });

  it('converts timestamps to UTC epoch seconds', () => {
    expect(toChartTime('2024-01-01T00:00:00Z')).toBe(1704067200);
    expect(toChartTime('1970-01-01T00:00:00Z')).toBe(0);
  });

  it('creates the chart, sets sorted candles and draws markers', () => {
    const candles = [makeCandle(2), makeCandle(0), makeCandle(1)];
    const signals: Signal[] = [
      { index: 1, timestamp: candles[1].timestamp, direction: 'long', score: 0.6, factors: {} },
    ];
    const trades: Trade[] = [makeTrade(0)];
    const { unmount } = render(<Chart candles={candles} signals={signals} trades={trades} />);

    expect(mockCreateChart).toHaveBeenCalledTimes(1);
    expect(mockAddCandlestickSeries).toHaveBeenCalledTimes(1);
    expect(screen.getByTestId('price-chart')).toBeInTheDocument();

    expect(mockSetData).toHaveBeenCalledTimes(1);
    const plotted = mockSetData.mock.calls[0][0] as Array<{ time: number; close: number }>;
    expect(plotted).toHaveLength(3);
    expect(plotted[0].time).toBeLessThan(plotted[1].time);
    expect(plotted[1].time).toBeLessThan(plotted[2].time);

    const markers = mockSetMarkers.mock.calls[0][0] as Array<{ shape: string; text?: string }>;
    expect(markers).toHaveLength(3); // signal + entry + exit
    expect(markers.some((marker) => marker.shape === 'arrowUp')).toBe(true);
    expect(markers.some((marker) => marker.shape === 'circle')).toBe(true);
    expect(markers.some((marker) => marker.shape === 'square')).toBe(true);
    expect(mockFitContent).toHaveBeenCalled();

    unmount();
    expect(mockRemove).toHaveBeenCalled();
  });

  it('hides markers when toggles are off and handles empty candles', () => {
    render(<Chart candles={[]} signals={[]} trades={[]} showSignals={false} showTrades={false} />);
    expect(mockSetData).toHaveBeenCalledWith([]);
    expect(mockSetMarkers).toHaveBeenCalledWith([]);
    expect(screen.getByText('No candles to display')).toBeInTheDocument();
  });
});
