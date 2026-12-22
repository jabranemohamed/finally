"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import type { PriceMap, WatchlistItem } from "@/lib/types";
import { formatPrice, formatPercent } from "@/lib/format";
import { addToWatchlist, removeFromWatchlist } from "@/lib/api";
import Sparkline from "./Sparkline";

/** Must match the animation duration of .price-flash-* in app/globals.css. */
const FLASH_MS = 500;

interface WatchlistProps {
  items: WatchlistItem[];
  prices: PriceMap;
  getHistory: (ticker: string) => number[];
  selectedTicker: string | null;
  onSelectTicker: (ticker: string) => void;
  onRefresh: () => void;
}

export default function Watchlist({
  items,
  prices,
  getHistory,
  selectedTicker,
  onSelectTicker,
  onRefresh,
}: WatchlistProps) {
  const [addInput, setAddInput] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const prevPricesRef = useRef<Record<string, number>>({});
  const rowRefs = useRef<Record<string, HTMLTableRowElement | null>>({});
  const flashTimers = useRef<Record<string, ReturnType<typeof setTimeout>>>({});

  // Flash each row green on an uptick and red on a downtick, then strip the
  // class again once the animation has finished. One timer per ticker, replaced
  // rather than stacked, and all of them cleared on unmount so nothing leaks
  // across rerenders.
  useEffect(() => {
    const timers = flashTimers.current;

    for (const [ticker, update] of Object.entries(prices)) {
      const prev = prevPricesRef.current[ticker];
      prevPricesRef.current[ticker] = update.price;

      if (prev === undefined || prev === update.price) continue;

      const row = rowRefs.current[ticker];
      if (!row) continue;

      const cls = update.price > prev ? "price-flash-up" : "price-flash-down";
      clearTimeout(timers[ticker]);
      row.classList.remove("price-flash-up", "price-flash-down");
      // Force a reflow so the animation restarts even on a back-to-back tick.
      void row.offsetWidth;
      row.classList.add(cls);

      timers[ticker] = setTimeout(() => {
        row.classList.remove("price-flash-up", "price-flash-down");
        delete timers[ticker];
      }, FLASH_MS);
    }
  }, [prices]);

  useEffect(() => {
    const timers = flashTimers.current;
    return () => {
      for (const timer of Object.values(timers)) clearTimeout(timer);
    };
  }, []);

  const handleAdd = useCallback(async () => {
    const ticker = addInput.trim().toUpperCase();
    if (!ticker || busy) return;

    setBusy(true);
    setError(null);
    try {
      await addToWatchlist(ticker);
      setAddInput("");
      onRefresh();
    } catch (err) {
      setError(err instanceof Error ? err.message : `Could not add ${ticker}`);
    } finally {
      setBusy(false);
    }
  }, [addInput, busy, onRefresh]);

  const handleRemove = useCallback(
    async (ticker: string, e: React.MouseEvent) => {
      e.stopPropagation();
      setError(null);
      try {
        await removeFromWatchlist(ticker);
        onRefresh();
      } catch (err) {
        setError(err instanceof Error ? err.message : `Could not remove ${ticker}`);
      }
    },
    [onRefresh]
  );

  return (
    <div data-testid="watchlist" className="flex flex-col h-full">
      <div className="flex items-center justify-between px-3 py-2 border-b border-border">
        <h2 className="text-xs font-bold text-text-secondary uppercase tracking-wider">
          Watchlist
        </h2>
        <div className="flex items-center gap-1">
          <input
            type="text"
            value={addInput}
            onChange={(e) => setAddInput(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter") handleAdd();
            }}
            placeholder="Add ticker"
            aria-label="Add ticker"
            data-testid="watchlist-add-input"
            className="w-20 bg-bg-primary border border-border rounded px-1.5 py-0.5 text-xs text-text-primary placeholder:text-text-muted focus:outline-none focus:border-accent-blue uppercase"
          />
          <button
            onClick={handleAdd}
            disabled={busy}
            aria-label="Add ticker to watchlist"
            data-testid="watchlist-add-button"
            className="text-xs text-accent-blue hover:text-accent-yellow px-1 disabled:opacity-50"
          >
            +
          </button>
        </div>
      </div>

      {error && (
        <div
          data-testid="watchlist-error"
          role="alert"
          className="px-3 py-1 text-xs text-loss border-b border-border"
        >
          {error}
        </div>
      )}

      <div className="flex-1 overflow-y-auto">
        <table className="w-full text-xs">
          <thead>
            <tr className="text-text-muted border-b border-border">
              <th className="text-left px-3 py-1.5 font-normal">Ticker</th>
              <th className="text-right px-2 py-1.5 font-normal">Price</th>
              <th className="text-right px-2 py-1.5 font-normal">Chg%</th>
              <th className="text-right px-3 py-1.5 font-normal">Chart</th>
              <th className="w-6"></th>
            </tr>
          </thead>
          <tbody>
            {items.map((item) => {
              const update = prices[item.ticker];
              const price = update?.price ?? item.price ?? 0;
              const changePct = update?.change_percent ?? item.change_percent ?? 0;
              const direction = update?.direction ?? item.direction ?? "flat";
              const isSelected = selectedTicker === item.ticker;

              return (
                <tr
                  key={item.ticker}
                  ref={(el) => {
                    rowRefs.current[item.ticker] = el;
                  }}
                  onClick={() => onSelectTicker(item.ticker)}
                  data-testid={`watchlist-row-${item.ticker}`}
                  data-ticker={item.ticker}
                  className={`cursor-pointer border-b border-border/50 hover:bg-bg-hover transition-colors ${
                    isSelected ? "bg-bg-hover" : ""
                  }`}
                >
                  <td
                    data-testid={`watchlist-ticker-${item.ticker}`}
                    className="px-3 py-1.5 font-bold text-text-primary"
                  >
                    {item.ticker}
                  </td>
                  <td
                    data-testid={`watchlist-price-${item.ticker}`}
                    className="text-right px-2 py-1.5 tabular-nums"
                  >
                    {formatPrice(price)}
                  </td>
                  <td
                    data-testid={`watchlist-change-${item.ticker}`}
                    className={`text-right px-2 py-1.5 tabular-nums ${
                      direction === "up"
                        ? "text-gain"
                        : direction === "down"
                        ? "text-loss"
                        : "text-text-muted"
                    }`}
                  >
                    {formatPercent(changePct)}
                  </td>
                  <td
                    data-testid={`watchlist-sparkline-${item.ticker}`}
                    className="text-right px-3 py-1.5"
                  >
                    <Sparkline data={getHistory(item.ticker)} />
                  </td>
                  <td className="pr-2">
                    <button
                      onClick={(e) => handleRemove(item.ticker, e)}
                      data-testid={`watchlist-remove-${item.ticker}`}
                      aria-label={`Remove ${item.ticker} from watchlist`}
                      className="text-text-muted hover:text-loss text-xs leading-none"
                      title="Remove from watchlist"
                    >
                      x
                    </button>
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </div>
  );
}
