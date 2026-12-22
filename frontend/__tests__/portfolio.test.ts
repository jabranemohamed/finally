import {
  applyLivePrices,
  computeTotalValue,
  computeTotalUnrealizedPnl,
  pnlDirection,
} from "@/lib/portfolio";
import type { Position, PriceMap } from "@/lib/types";

function position(overrides: Partial<Position> = {}): Position {
  return {
    ticker: "AAPL",
    quantity: 10,
    avg_cost: 180,
    current_price: 180,
    unrealized_pnl: 0,
    pnl_percent: 0,
    market_value: 1800,
    ...overrides,
  };
}

function priceMap(entries: Record<string, number>): PriceMap {
  const out: PriceMap = {};
  for (const [ticker, price] of Object.entries(entries)) {
    out[ticker] = {
      ticker,
      price,
      previous_price: price,
      timestamp: 0,
      change: 0,
      change_percent: 0,
      direction: "flat",
    };
  }
  return out;
}

describe("applyLivePrices", () => {
  it("re-prices a position against the live price", () => {
    const [p] = applyLivePrices([position()], priceMap({ AAPL: 190 }));

    expect(p.current_price).toBe(190);
    expect(p.market_value).toBe(1900);
    expect(p.unrealized_pnl).toBe(100);
    expect(p.pnl_percent).toBeCloseTo(5.5556, 3);
  });

  it("produces a negative P&L when the price falls below cost", () => {
    const [p] = applyLivePrices([position()], priceMap({ AAPL: 170 }));

    expect(p.unrealized_pnl).toBe(-100);
    expect(p.pnl_percent).toBeCloseTo(-5.5556, 3);
  });

  it("reports zero P&L at exactly the average cost", () => {
    const [p] = applyLivePrices([position()], priceMap({ AAPL: 180 }));

    expect(p.unrealized_pnl).toBe(0);
    expect(p.pnl_percent).toBe(0);
  });

  it("leaves a position untouched when no live price is available", () => {
    const original = position({ current_price: 185, unrealized_pnl: 50 });

    expect(applyLivePrices([original], {})[0]).toBe(original);
  });

  it("ignores a non-finite live price rather than producing NaN", () => {
    const original = position();

    expect(applyLivePrices([original], priceMap({ AAPL: NaN }))[0]).toBe(original);
  });

  it("handles fractional share quantities", () => {
    const [p] = applyLivePrices(
      [position({ quantity: 2.5, avg_cost: 100 })],
      priceMap({ AAPL: 120 })
    );

    expect(p.market_value).toBe(300);
    expect(p.unrealized_pnl).toBe(50);
    expect(p.pnl_percent).toBeCloseTo(20, 6);
  });

  it("avoids dividing by zero when the cost basis is zero", () => {
    const [p] = applyLivePrices(
      [position({ quantity: 0, avg_cost: 0 })],
      priceMap({ AAPL: 190 })
    );

    expect(p.pnl_percent).toBe(0);
    expect(Number.isNaN(p.pnl_percent)).toBe(false);
  });

  it("re-prices only the positions that have a live price", () => {
    const positions = [position(), position({ ticker: "TSLA", avg_cost: 250 })];

    const [aapl, tsla] = applyLivePrices(positions, priceMap({ AAPL: 190 }));

    expect(aapl.current_price).toBe(190);
    expect(tsla).toBe(positions[1]);
  });

  it("does not mutate the input", () => {
    const original = position();
    applyLivePrices([original], priceMap({ AAPL: 999 }));

    expect(original.current_price).toBe(180);
    expect(original.market_value).toBe(1800);
  });
});

describe("computeTotalValue", () => {
  it("is just the cash when there are no positions", () => {
    expect(computeTotalValue(10000, [])).toBe(10000);
  });

  it("adds the market value of every position to the cash", () => {
    const positions = [
      position({ market_value: 1900 }),
      position({ ticker: "TSLA", market_value: 1200 }),
    ];

    expect(computeTotalValue(7000, positions)).toBe(10100);
  });
});

describe("computeTotalUnrealizedPnl", () => {
  it("is zero with no positions", () => {
    expect(computeTotalUnrealizedPnl([])).toBe(0);
  });

  it("nets gains against losses", () => {
    const positions = [
      position({ unrealized_pnl: 100 }),
      position({ ticker: "TSLA", unrealized_pnl: -40 }),
    ];

    expect(computeTotalUnrealizedPnl(positions)).toBe(60);
  });
});

describe("pnlDirection", () => {
  it.each([
    [12.5, "profit"],
    [-3, "loss"],
    [0, "flat"],
  ] as const)("maps %p to %p", (pnl, expected) => {
    expect(pnlDirection(pnl)).toBe(expected);
  });
});
