import type {
  Portfolio,
  TradeRequest,
  TradeResponse,
  WatchlistItem,
  PortfolioSnapshot,
  ChatResponse,
  ChatMessage,
} from "./types";

const BASE = "/api";

/** An HTTP error carrying the backend's `{"detail": "..."}` message. */
export class ApiError extends Error {
  readonly status: number;

  constructor(status: number, message: string) {
    super(message);
    this.name = "ApiError";
    this.status = status;
  }
}

/**
 * Unique id for client-side-only records (optimistic chat messages).
 * `crypto.randomUUID` only exists in secure contexts, so fall back to a
 * random string when the app is served over plain HTTP on a LAN address.
 */
export function uid(): string {
  if (typeof crypto !== "undefined" && typeof crypto.randomUUID === "function") {
    return crypto.randomUUID();
  }
  return `id-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 10)}`;
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${BASE}${path}`, {
    headers: { "Content-Type": "application/json" },
    ...init,
  });

  if (!res.ok) {
    // The backend reports validation failures as 400 with {"detail": "..."}.
    // Surface that text directly so the UI can show something a user understands.
    const body = await res.text();
    let detail = body;
    try {
      const parsed = JSON.parse(body);
      if (parsed && typeof parsed.detail === "string") {
        detail = parsed.detail;
      }
    } catch {
      // Not JSON - fall back to the raw body.
    }
    throw new ApiError(res.status, detail || `Request failed (${res.status})`);
  }

  return res.json();
}

/** GET /api/portfolio - field names per TEAM.md 2.1. */
export async function getPortfolio(): Promise<Portfolio> {
  const data = await request<{
    positions?: Portfolio["positions"];
    cash_balance?: number;
    total_value?: number;
    total_unrealized_pnl?: number;
  }>("/portfolio");

  return {
    positions: data.positions ?? [],
    cash_balance: data.cash_balance ?? 0,
    total_value: data.total_value ?? 0,
    total_unrealized_pnl: data.total_unrealized_pnl ?? 0,
  };
}

export async function executeTrade(trade: TradeRequest): Promise<TradeResponse> {
  const data = await request<{ trade: TradeResponse }>("/portfolio/trade", {
    method: "POST",
    body: JSON.stringify(trade),
  });
  return data.trade;
}

export async function getPortfolioHistory(): Promise<PortfolioSnapshot[]> {
  const data = await request<{ snapshots?: PortfolioSnapshot[] }>("/portfolio/history");
  return data.snapshots ?? [];
}

/** GET /api/watchlist - items per TEAM.md 2.1. */
export async function getWatchlist(): Promise<WatchlistItem[]> {
  const data = await request<{ items?: WatchlistItem[] }>("/watchlist");
  return data.items ?? [];
}

export async function addToWatchlist(ticker: string): Promise<void> {
  await request("/watchlist", {
    method: "POST",
    body: JSON.stringify({ ticker }),
  });
}

export async function removeFromWatchlist(ticker: string): Promise<void> {
  await request(`/watchlist/${encodeURIComponent(ticker)}`, { method: "DELETE" });
}

/**
 * POST /api/chat -> {message, trades[], watchlist_changes[], errors[]}.
 *
 * `errors[]` is the authoritative, deduped list: the backend already folds every
 * per-action `error` into it (app/routes/chat.py `_collect_errors`). Reading both
 * would show each failure twice, so the per-action `error` key is used only to
 * tell a failed action apart from an executed one.
 */
export async function sendChatMessage(message: string): Promise<ChatResponse> {
  const data = await request<{
    message?: string;
    trades?: Array<{
      ticker: string;
      side?: string;
      quantity?: number;
      price?: number;
      status?: string;
      error?: string;
    }>;
    watchlist_changes?: Array<{
      ticker: string;
      action?: string;
      status?: string;
      error?: string;
    }>;
    errors?: string[];
  }>("/chat", {
    method: "POST",
    body: JSON.stringify({ message }),
  });

  const trades = data.trades ?? [];
  const watchlistChanges = data.watchlist_changes ?? [];

  const executedTrades: TradeResponse[] = trades
    .filter((t) => !t.error)
    .map((t) => ({
      id: uid(),
      ticker: t.ticker,
      side: (t.side === "sell" ? "sell" : "buy") as "buy" | "sell",
      quantity: t.quantity ?? 0,
      price: t.price ?? 0,
      executed_at: new Date().toISOString(),
    }));

  const appliedWatchlistChanges = watchlistChanges
    .filter((w) => !w.error)
    .map((w) => ({
      ticker: w.ticker,
      action: (w.action === "remove" ? "remove" : "add") as "add" | "remove",
    }));

  const errors = data.errors ?? [];

  const assistantMessage: ChatMessage = {
    id: uid(),
    role: "assistant",
    content: data.message ?? "",
    actions: {
      trades: executedTrades.length > 0 ? executedTrades : undefined,
      watchlist_changes:
        appliedWatchlistChanges.length > 0 ? appliedWatchlistChanges : undefined,
      errors: errors.length > 0 ? errors : undefined,
    },
    created_at: new Date().toISOString(),
  };

  return { message: assistantMessage };
}

export async function getHealth(): Promise<{ status: string }> {
  return request<{ status: string }>("/health");
}
