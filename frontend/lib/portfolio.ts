import type { Position, PriceMap } from "./types";

/**
 * Re-price positions against the live SSE prices.
 *
 * The REST portfolio poll only refreshes every few seconds, so between polls the
 * server-supplied `current_price` goes stale. These are the same formulas the
 * backend uses in app/routes/portfolio.py, applied to the live price so the
 * positions table and heatmap track the stream.
 *
 * Positions with no live price keep the server's values untouched.
 */
export function applyLivePrices(positions: Position[], prices: PriceMap): Position[] {
  return positions.map((pos) => {
    const live = prices[pos.ticker]?.price;
    if (typeof live !== "number" || !Number.isFinite(live)) return pos;

    const marketValue = live * pos.quantity;
    const costBasis = pos.avg_cost * pos.quantity;
    const unrealizedPnl = marketValue - costBasis;

    return {
      ...pos,
      current_price: live,
      market_value: marketValue,
      unrealized_pnl: unrealizedPnl,
      pnl_percent: costBasis === 0 ? 0 : (unrealizedPnl / costBasis) * 100,
    };
  });
}

/** Total portfolio value: cash plus the market value of every position. */
export function computeTotalValue(cash: number, positions: Position[]): number {
  return positions.reduce((sum, p) => sum + p.market_value, cash);
}

/** Sum of unrealized P&L across every position. */
export function computeTotalUnrealizedPnl(positions: Position[]): number {
  return positions.reduce((sum, p) => sum + p.unrealized_pnl, 0);
}

/** Direction label used for the heatmap's `data-pnl-direction` attribute. */
export function pnlDirection(pnl: number): "profit" | "loss" | "flat" {
  if (pnl > 0) return "profit";
  if (pnl < 0) return "loss";
  return "flat";
}
