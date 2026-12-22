"use client";

import { useState } from "react";
import { executeTrade } from "@/lib/api";
import type { PriceMap } from "@/lib/types";
import { formatPrice } from "@/lib/format";

interface TradeBarProps {
  prices: PriceMap;
  onTradeExecuted: () => void;
}

export default function TradeBar({ prices, onTradeExecuted }: TradeBarProps) {
  const [ticker, setTicker] = useState("");
  const [quantity, setQuantity] = useState("");
  const [status, setStatus] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [pending, setPending] = useState(false);

  const currentPrice = prices[ticker.trim().toUpperCase()]?.price;

  async function handleTrade(side: "buy" | "sell") {
    if (pending) return;

    const t = ticker.trim().toUpperCase();
    const qty = Number(quantity);

    if (!t || !Number.isFinite(qty) || qty <= 0) {
      setStatus(null);
      setError("Enter a valid ticker and quantity");
      return;
    }

    setPending(true);
    setStatus(null);
    setError(null);
    try {
      const result = await executeTrade({ ticker: t, quantity: qty, side });
      setStatus(
        `${side.toUpperCase()} ${result.quantity} ${result.ticker} @ ${formatPrice(result.price)}`
      );
      setTicker("");
      setQuantity("");
      onTradeExecuted();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Trade failed");
    } finally {
      setPending(false);
    }
  }

  return (
    <div
      data-testid="trade-bar"
      className="flex flex-col gap-2 px-3 py-2 border-t border-border bg-bg-panel"
    >
      <div className="flex items-center gap-2">
        <input
          type="text"
          value={ticker}
          onChange={(e) => setTicker(e.target.value)}
          placeholder="Ticker"
          aria-label="Ticker"
          data-testid="trade-ticker-input"
          className="w-20 bg-bg-primary border border-border rounded px-2 py-1 text-xs text-text-primary placeholder:text-text-muted focus:outline-none focus:border-accent-blue uppercase"
        />
        <input
          type="number"
          value={quantity}
          onChange={(e) => setQuantity(e.target.value)}
          placeholder="Qty"
          aria-label="Quantity"
          data-testid="trade-quantity-input"
          min="0"
          step="any"
          className="w-20 bg-bg-primary border border-border rounded px-2 py-1 text-xs text-text-primary placeholder:text-text-muted focus:outline-none focus:border-accent-blue"
        />
        {currentPrice !== undefined && (
          <span
            data-testid="trade-current-price"
            className="text-text-muted text-xs tabular-nums"
          >
            @{formatPrice(currentPrice)}
          </span>
        )}
        <button
          onClick={() => handleTrade("buy")}
          disabled={pending}
          data-testid="trade-buy-button"
          className="px-3 py-1 rounded text-xs font-bold bg-gain hover:bg-gain/80 text-white transition-colors disabled:opacity-50"
        >
          BUY
        </button>
        <button
          onClick={() => handleTrade("sell")}
          disabled={pending}
          data-testid="trade-sell-button"
          className="px-3 py-1 rounded text-xs font-bold bg-loss hover:bg-loss/80 text-white transition-colors disabled:opacity-50"
        >
          SELL
        </button>
      </div>

      {error && (
        <div data-testid="trade-error" role="alert" className="text-xs text-loss">
          {error}
        </div>
      )}
      {status && !error && (
        <div data-testid="trade-status" className="text-xs text-gain">
          {status}
        </div>
      )}
    </div>
  );
}
