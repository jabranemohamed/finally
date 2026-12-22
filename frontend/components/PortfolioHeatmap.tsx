"use client";

import type { Position } from "@/lib/types";
import { formatPercent } from "@/lib/format";
import { pnlDirection } from "@/lib/portfolio";

interface PortfolioHeatmapProps {
  positions: Position[];
}

/** Treemap tile colour: deeper green with profit, deeper red with loss. */
function pnlColor(pct: number): string {
  if (pct > 5) return "#26a641";
  if (pct > 2) return "#2ea043";
  if (pct > 0) return "#1a5c2b";
  if (pct === 0) return "#30363d";
  if (pct > -2) return "#6e2b28";
  if (pct > -5) return "#b62324";
  return "#f85149";
}

export default function PortfolioHeatmap({ positions }: PortfolioHeatmapProps) {
  const totalValue = positions.reduce((sum, p) => sum + p.market_value, 0);

  return (
    <div data-testid="portfolio-heatmap" className="flex flex-col h-full">
      <div className="px-3 py-2 border-b border-border">
        <h2 className="text-xs font-bold text-text-secondary uppercase tracking-wider">
          Portfolio Heatmap
        </h2>
      </div>

      {positions.length === 0 ? (
        <div
          data-testid="heatmap-empty"
          className="flex items-center justify-center flex-1 text-text-muted text-xs"
        >
          No positions to display
        </div>
      ) : (
        <div className="flex-1 flex flex-wrap gap-1 p-2 content-start min-h-0 overflow-hidden">
          {positions.map((pos) => {
            // Tiles are sized by portfolio weight and coloured by P&L.
            const weight = totalValue > 0 ? pos.market_value / totalValue : 0;
            const basis = Math.max(weight * 100, 12);

            return (
              <div
                key={pos.ticker}
                data-testid={`heatmap-tile-${pos.ticker}`}
                data-ticker={pos.ticker}
                data-pnl-direction={pnlDirection(pos.unrealized_pnl)}
                title={`${pos.ticker} ${formatPercent(pos.pnl_percent)}`}
                className="rounded flex flex-col items-center justify-center text-xs font-bold"
                style={{
                  backgroundColor: pnlColor(pos.pnl_percent),
                  flexBasis: `${basis}%`,
                  flexGrow: weight * 10,
                  minHeight: "48px",
                  padding: "4px",
                }}
              >
                <span className="text-white text-[11px]">{pos.ticker}</span>
                <span className="text-white/80 text-[9px]">
                  {formatPercent(pos.pnl_percent)}
                </span>
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}
