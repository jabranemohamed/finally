"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import type { PriceMap, PriceUpdate, ConnectionStatus } from "./types";

/** Max sparkline data points to keep per ticker */
const MAX_HISTORY = 120;

/**
 * Hook that connects to the SSE price stream at /api/stream/prices.
 *
 * Returns live prices, per-ticker price history (for sparklines), and the
 * connection status.
 *
 * Reconnection is left entirely to EventSource, which retries on its own using
 * the `retry: 1000` directive the backend sends. We only read `readyState` to
 * report status - hand-rolling a retry loop here would race the browser's.
 *
 * Sparkline history accumulates on the client from the stream since page load,
 * so it starts empty and fills in. That is the intended behaviour.
 */
export function usePrices() {
  const [prices, setPrices] = useState<PriceMap>({});
  const [status, setStatus] = useState<ConnectionStatus>("reconnecting");
  const historyRef = useRef<Record<string, number[]>>({});

  const getHistory = useCallback((ticker: string): number[] => {
    return historyRef.current[ticker] ?? [];
  }, []);

  useEffect(() => {
    const es = new EventSource("/api/stream/prices");
    const history = historyRef.current;

    es.onopen = () => {
      setStatus("connected");
    };

    es.onmessage = (event) => {
      let data: Record<string, PriceUpdate>;
      try {
        data = JSON.parse(event.data);
      } catch {
        return; // Ignore malformed events.
      }
      if (!data || typeof data !== "object") return;

      setPrices(data);

      // Accumulate price history for the sparklines.
      for (const [ticker, update] of Object.entries(data)) {
        if (typeof update?.price !== "number") continue;
        const arr = history[ticker] ?? (history[ticker] = []);
        arr.push(update.price);
        if (arr.length > MAX_HISTORY) {
          arr.shift();
        }
      }
    };

    es.onerror = () => {
      // EventSource sets readyState to CONNECTING while it retries by itself,
      // and to CLOSED only when it has given up for good.
      setStatus(es.readyState === EventSource.CLOSED ? "disconnected" : "reconnecting");
    };

    return () => {
      es.close();
    };
  }, []);

  return { prices, status, getHistory };
}
