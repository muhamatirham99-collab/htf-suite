'use client';

import { useEffect, useRef } from 'react';
import {
  ColorType,
  CrosshairMode,
  createChart,
  type IChartApi,
  type ISeriesApi,
  type SeriesMarker,
  type Time,
  type UTCTimestamp,
} from 'lightweight-charts';
import type { Candle, Signal, Trade } from '@/lib/types';

export interface ChartProps {
  candles: Candle[];
  signals?: Signal[];
  trades?: Trade[];
  height?: number;
  showSignals?: boolean;
  showTrades?: boolean;
}

export const DEFAULT_CHART_HEIGHT = 420;

/** Convert an ISO timestamp into a lightweight-charts UTC epoch (seconds). */
export function toChartTime(timestamp: string): UTCTimestamp {
  const ms = new Date(timestamp).getTime();
  return Math.floor((Number.isFinite(ms) ? ms : 0) / 1000) as UTCTimestamp;
}

export default function Chart({
  candles,
  signals,
  trades,
  height = DEFAULT_CHART_HEIGHT,
  showSignals = true,
  showTrades = true,
}: ChartProps) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const chartRef = useRef<IChartApi | null>(null);
  const seriesRef = useRef<ISeriesApi<'Candlestick'> | null>(null);

  // Create the chart once on mount; resize observer keeps width in sync.
  useEffect(() => {
    const container = containerRef.current;
    if (!container) {
      return undefined;
    }
    const chart = createChart(container, {
      width: container.clientWidth || 800,
      height,
      layout: {
        background: { type: ColorType.Solid, color: 'transparent' },
        textColor: '#94a3b8',
        fontFamily: 'ui-monospace, SFMono-Regular, Menlo, monospace',
        fontSize: 11,
      },
      grid: {
        vertLines: { color: 'rgba(148, 163, 184, 0.06)' },
        horzLines: { color: 'rgba(148, 163, 184, 0.06)' },
      },
      crosshair: { mode: CrosshairMode.Normal },
      rightPriceScale: { borderColor: 'rgba(148, 163, 184, 0.12)' },
      timeScale: {
        borderColor: 'rgba(148, 163, 184, 0.12)',
        timeVisible: true,
        secondsVisible: false,
      },
      handleScroll: true,
      handleScale: true,
    });
    const series = chart.addCandlestickSeries({
      upColor: '#22c55e',
      downColor: '#ef4444',
      borderUpColor: '#22c55e',
      borderDownColor: '#ef4444',
      wickUpColor: '#4ade80',
      wickDownColor: '#f87171',
    });
    chartRef.current = chart;
    seriesRef.current = series;

    const handleResize = () => {
      if (container.clientWidth > 0) {
        chart.applyOptions({ width: container.clientWidth });
      }
    };
    let observer: ResizeObserver | null = null;
    if (typeof ResizeObserver !== 'undefined') {
      observer = new ResizeObserver(handleResize);
      observer.observe(container);
    } else if (typeof window !== 'undefined') {
      window.addEventListener('resize', handleResize);
    }

    const currentChart = chart;
    return () => {
      observer?.disconnect();
      if (typeof window !== 'undefined') {
        window.removeEventListener('resize', handleResize);
      }
      currentChart.remove();
      chartRef.current = null;
      seriesRef.current = null;
    };
    // `height` is applied by the dedicated effect below so the chart is not
    // recreated when the container height changes.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    chartRef.current?.applyOptions({ height });
  }, [height]);

  // Push candles + markers whenever data or toggles change.
  useEffect(() => {
    const series = seriesRef.current;
    if (!series) {
      return;
    }
    const seen = new Set<number>();
    const data = candles
      .map((candle) => ({
        time: toChartTime(candle.timestamp),
        open: candle.open,
        high: candle.high,
        low: candle.low,
        close: candle.close,
      }))
      .filter((point) => {
        const key = point.time as number;
        if (seen.has(key)) {
          return false;
        }
        seen.add(key);
        return true;
      })
      .sort((a, b) => (a.time as number) - (b.time as number));
    series.setData(data);

    const markers: SeriesMarker<Time>[] = [];
    if (showSignals && signals && signals.length > 0) {
      for (const signal of signals.slice(-200)) {
        const isLong = signal.direction === 'long';
        markers.push({
          time: toChartTime(signal.timestamp),
          position: isLong ? 'belowBar' : 'aboveBar',
          color: isLong ? '#22c55e' : '#f43f5e',
          shape: isLong ? 'arrowUp' : 'arrowDown',
          text: isLong ? 'L' : 'S',
        });
      }
    }
    if (showTrades && trades && trades.length > 0) {
      for (const trade of trades.slice(-100)) {
        const isLong = trade.direction === 'long';
        markers.push({
          time: toChartTime(trade.entry_time),
          position: isLong ? 'belowBar' : 'aboveBar',
          color: isLong ? '#38bdf8' : '#a78bfa',
          shape: 'circle',
          text: isLong ? 'Buy' : 'Sell',
        });
        markers.push({
          time: toChartTime(trade.exit_time),
          position: trade.pnl >= 0 ? 'aboveBar' : 'belowBar',
          color: trade.pnl >= 0 ? '#22c55e' : '#ef4444',
          shape: 'square',
          text: `${trade.pnl >= 0 ? '+' : ''}${trade.r_multiple.toFixed(1)}R`,
        });
      }
    }
    markers.sort((a, b) => (a.time as number) - (b.time as number));
    series.setMarkers(markers);
    chartRef.current?.timeScale().fitContent();
  }, [candles, signals, trades, showSignals, showTrades]);

  return (
    <div className="relative w-full overflow-hidden rounded-xl" data-testid="price-chart">
      <div ref={containerRef} className="w-full" style={{ height }} />
      {candles.length === 0 ? (
        <div className="pointer-events-none absolute inset-0 flex items-center justify-center text-xs text-slate-500">
          No candles to display
        </div>
      ) : null}
    </div>
  );
}
