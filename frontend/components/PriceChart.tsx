"use client";

import { useEffect, useRef } from "react";
import {
  createChart,
  LineSeries,
  type IChartApi,
  type ISeriesApi,
  type LineData,
  type Time,
} from "lightweight-charts";

interface PriceChartProps {
  ticker: string | null;
  getHistory: (ticker: string) => number[];
  /**
   * Latest streamed price for `ticker`. Only used as a change signal: the
   * history itself lives in a ref, so without this the chart would never know
   * a new point had arrived.
   */
  livePrice?: number;
}

export default function PriceChart({ ticker, getHistory, livePrice }: PriceChartProps) {
  const containerRef = useRef<HTMLDivElement>(null);
  const chartRef = useRef<IChartApi | null>(null);
  const seriesRef = useRef<ISeriesApi<"Line"> | null>(null);

  // Create the chart once. The container below is always mounted - rendering it
  // conditionally would mean the ref is null on the first pass and, with an
  // empty dependency list, the chart would never be created at all.
  useEffect(() => {
    const container = containerRef.current;
    if (!container) return;

    const chart = createChart(container, {
      layout: {
        background: { color: "#161b22" },
        textColor: "#8b949e",
        fontFamily: "ui-monospace, monospace",
        fontSize: 11,
      },
      grid: {
        vertLines: { color: "#21262d" },
        horzLines: { color: "#21262d" },
      },
      crosshair: {
        vertLine: { color: "#30363d", labelBackgroundColor: "#30363d" },
        horzLine: { color: "#30363d", labelBackgroundColor: "#30363d" },
      },
      rightPriceScale: {
        borderColor: "#30363d",
      },
      timeScale: {
        borderColor: "#30363d",
        timeVisible: true,
        secondsVisible: false,
      },
    });

    const series = chart.addSeries(LineSeries, {
      color: "#209dd7",
      lineWidth: 2,
      crosshairMarkerRadius: 4,
      crosshairMarkerBackgroundColor: "#209dd7",
    });

    chartRef.current = chart;
    seriesRef.current = series;

    const ro = new ResizeObserver((entries) => {
      for (const entry of entries) {
        const { width, height } = entry.contentRect;
        if (width > 0 && height > 0) {
          chart.applyOptions({ width, height });
        }
      }
    });
    ro.observe(container);

    return () => {
      ro.disconnect();
      chart.remove();
      chartRef.current = null;
      seriesRef.current = null;
    };
  }, []);

  // Redraw whenever the selected ticker changes or a new price arrives.
  // setData with the whole window (at most MAX_HISTORY points) rather than
  // update() - it is just as cheap here and cannot trip over the
  // strictly-ascending-time rule that update() enforces.
  useEffect(() => {
    const series = seriesRef.current;
    if (!series) return;

    if (!ticker) {
      series.setData([]);
      return;
    }

    const history = getHistory(ticker);
    if (history.length === 0) {
      series.setData([]);
      return;
    }

    // History carries prices only, so space the points one second apart ending
    // at the present moment.
    const now = Math.floor(Date.now() / 1000);
    const data: LineData[] = history.map((price, i) => ({
      time: (now - (history.length - 1 - i)) as Time,
      value: price,
    }));

    series.setData(data);
  }, [ticker, getHistory, livePrice]);

  // Reset the viewport when the user picks a different ticker.
  useEffect(() => {
    chartRef.current?.timeScale().fitContent();
  }, [ticker]);

  return (
    <div
      data-testid="price-chart"
      data-ticker={ticker ?? ""}
      className="flex flex-col h-full"
    >
      <div className="px-3 py-2 border-b border-border">
        <h2
          data-testid="price-chart-title"
          className="text-xs font-bold text-text-secondary uppercase tracking-wider"
        >
          {ticker ? `${ticker} -- Price Chart` : "Price Chart"}
        </h2>
      </div>
      <div className="relative flex-1 min-h-0">
        <div ref={containerRef} className="absolute inset-0" />
        {!ticker && (
          <div className="absolute inset-0 flex items-center justify-center text-text-muted text-sm pointer-events-none">
            Select a ticker from the watchlist
          </div>
        )}
      </div>
    </div>
  );
}
