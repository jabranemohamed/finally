"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import { usePrices } from "@/lib/use-prices";
import { getPortfolio, getWatchlist } from "@/lib/api";
import { applyLivePrices, computeTotalValue } from "@/lib/portfolio";
import type { Portfolio, WatchlistItem } from "@/lib/types";
import Header from "@/components/Header";
import Watchlist from "@/components/Watchlist";
import PriceChart from "@/components/PriceChart";
import PositionsTable from "@/components/PositionsTable";
import PortfolioHeatmap from "@/components/PortfolioHeatmap";
import PnlChart from "@/components/PnlChart";
import TradeBar from "@/components/TradeBar";
import ChatPanel from "@/components/ChatPanel";

/** How often to re-pull cash and positions from the REST API. */
const POLL_MS = 5000;
const STARTING_CASH = 10000;

async function fetchPortfolio(setter: (p: Portfolio) => void) {
  try {
    setter(await getPortfolio());
  } catch {
    // Transient - the next poll will pick it up.
  }
}

async function fetchWatchlist(setter: (w: WatchlistItem[]) => void) {
  try {
    setter(await getWatchlist());
  } catch {
    // Transient - the next poll will pick it up.
  }
}

export default function Home() {
  const { prices, status, getHistory } = usePrices();
  const [portfolio, setPortfolio] = useState<Portfolio | null>(null);
  const [watchlist, setWatchlist] = useState<WatchlistItem[]>([]);
  const [userSelectedTicker, setUserSelectedTicker] = useState<string | null>(null);

  // Effective selection: whatever the user clicked, else the first watchlist row.
  const selectedTicker = useMemo(() => {
    if (userSelectedTicker) return userSelectedTicker;
    return watchlist.length > 0 ? watchlist[0].ticker : null;
  }, [userSelectedTicker, watchlist]);

  const refreshWatchlist = useCallback(() => {
    fetchWatchlist(setWatchlist);
  }, []);

  const refreshAll = useCallback(() => {
    fetchPortfolio(setPortfolio);
    fetchWatchlist(setWatchlist);
  }, []);

  useEffect(() => {
    fetchPortfolio(setPortfolio);
    fetchWatchlist(setWatchlist);
    const interval = setInterval(() => {
      fetchPortfolio(setPortfolio);
      fetchWatchlist(setWatchlist);
    }, POLL_MS);
    return () => clearInterval(interval);
  }, []);

  // Re-price the polled positions against the live stream so P&L, the heatmap
  // and the header total move with the ticks instead of stepping every 5s.
  const cashBalance = portfolio?.cash_balance ?? STARTING_CASH;

  const livePositions = useMemo(
    () => applyLivePrices(portfolio?.positions ?? [], prices),
    [portfolio, prices]
  );

  const liveTotalValue = useMemo(
    () => computeTotalValue(cashBalance, livePositions),
    [cashBalance, livePositions]
  );

  const selectedPrice = selectedTicker ? prices[selectedTicker]?.price : undefined;

  return (
    <div className="h-screen flex flex-col overflow-hidden">
      <Header totalValue={liveTotalValue} cashBalance={cashBalance} status={status} />

      <div className="flex-1 flex min-h-0">
        {/* Left column: watchlist over the trade bar */}
        <div className="w-80 flex flex-col border-r border-border bg-bg-panel shrink-0">
          <div className="flex-1 min-h-0">
            <Watchlist
              items={watchlist}
              prices={prices}
              getHistory={getHistory}
              selectedTicker={selectedTicker}
              onSelectTicker={setUserSelectedTicker}
              onRefresh={refreshWatchlist}
            />
          </div>
          <TradeBar prices={prices} onTradeExecuted={refreshAll} />
        </div>

        {/* Centre: charts over positions */}
        <div className="flex-1 flex flex-col min-w-0">
          <div className="flex-1 flex min-h-0">
            <div className="flex-[2] border-r border-border min-w-0">
              <PriceChart
                ticker={selectedTicker}
                getHistory={getHistory}
                livePrice={selectedPrice}
              />
            </div>
            <div className="flex-1 min-w-0">
              <PortfolioHeatmap positions={livePositions} />
            </div>
          </div>

          <div className="h-[40%] flex border-t border-border min-h-0">
            <div className="flex-1 border-r border-border min-w-0">
              <PositionsTable positions={livePositions} />
            </div>
            <div className="flex-1 min-w-0">
              <PnlChart />
            </div>
          </div>
        </div>

        {/* Right column: AI chat */}
        <div className="w-80 shrink-0">
          <ChatPanel onTradeExecuted={refreshAll} />
        </div>
      </div>
    </div>
  );
}
