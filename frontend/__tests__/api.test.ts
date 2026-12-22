import {
  ApiError,
  addToWatchlist,
  executeTrade,
  getPortfolio,
  getPortfolioHistory,
  getWatchlist,
  removeFromWatchlist,
  sendChatMessage,
} from "@/lib/api";

const fetchMock = jest.fn();

beforeEach(() => {
  fetchMock.mockReset();
  global.fetch = fetchMock as unknown as typeof fetch;
});

function ok(body: unknown) {
  return Promise.resolve({
    ok: true,
    status: 200,
    json: () => Promise.resolve(body),
    text: () => Promise.resolve(JSON.stringify(body)),
  });
}

function fail(status: number, body: string) {
  return Promise.resolve({
    ok: false,
    status,
    json: () => Promise.resolve(JSON.parse(body)),
    text: () => Promise.resolve(body),
  });
}

/** The path the client called, relative to the page origin. */
function calledPath() {
  return fetchMock.mock.calls[0][0] as string;
}

describe("request paths", () => {
  it("calls same-origin relative /api/* paths with no host or port", async () => {
    fetchMock.mockReturnValue(ok({ positions: [], cash: 0, total_value: 0 }));
    await getPortfolio();

    expect(calledPath()).toBe("/api/portfolio");
    expect(calledPath()).not.toMatch(/^https?:/);
  });

  it("URL-encodes the ticker when removing from the watchlist", async () => {
    fetchMock.mockReturnValue(ok({ ticker: "BRK B", removed: true }));
    await removeFromWatchlist("BRK B");

    expect(calledPath()).toBe("/api/watchlist/BRK%20B");
    expect(fetchMock.mock.calls[0][1]).toMatchObject({ method: "DELETE" });
  });
});

describe("getPortfolio", () => {
  it("reads the TEAM.md 2.1 field names", async () => {
    fetchMock.mockReturnValue(
      ok({
        positions: [{ ticker: "AAPL" }],
        cash_balance: 8100.5,
        total_market_value: 1900,
        total_value: 10000.5,
        total_unrealized_pnl: 100,
        // Transition aliases the backend still emits; must be ignored.
        cash: -1,
        unrealized_pnl: -1,
      })
    );

    const p = await getPortfolio();

    expect(p.cash_balance).toBe(8100.5);
    expect(p.total_value).toBe(10000.5);
    expect(p.total_unrealized_pnl).toBe(100);
    expect(p.positions).toHaveLength(1);
  });

  it("defaults positions to an empty array when the key is absent", async () => {
    fetchMock.mockReturnValue(ok({ cash_balance: 10000, total_value: 10000 }));

    expect((await getPortfolio()).positions).toEqual([]);
  });
});

describe("getWatchlist", () => {
  it("reads the {items: [...]} key TEAM.md 2.1 specifies", async () => {
    fetchMock.mockReturnValue(
      ok({
        items: [{ ticker: "GOOGL", price: 175 }],
        // Transition alias the backend still emits; must be ignored.
        watchlist: [{ ticker: "WRONG", price: 0 }],
      })
    );

    expect(await getWatchlist()).toEqual([{ ticker: "GOOGL", price: 175 }]);
  });

  it("returns an empty list when the key is absent", async () => {
    fetchMock.mockReturnValue(ok({}));

    expect(await getWatchlist()).toEqual([]);
  });
});

describe("executeTrade", () => {
  it("POSTs {ticker, quantity, side} and unwraps the trade", async () => {
    fetchMock.mockReturnValue(
      ok({
        trade: {
          id: "t1",
          ticker: "AAPL",
          side: "buy",
          quantity: 5,
          price: 190.5,
          executed_at: "2025-01-01T00:00:00Z",
        },
        cash: 9047.5,
        total_value: 10000,
      })
    );

    const result = await executeTrade({ ticker: "AAPL", quantity: 5, side: "buy" });

    expect(calledPath()).toBe("/api/portfolio/trade");
    const init = fetchMock.mock.calls[0][1];
    expect(init.method).toBe("POST");
    expect(JSON.parse(init.body)).toEqual({
      ticker: "AAPL",
      quantity: 5,
      side: "buy",
    });
    expect(result.price).toBe(190.5);
  });

  it("raises the backend's detail text on a 400", async () => {
    fetchMock.mockReturnValue(
      fail(400, JSON.stringify({ detail: "Insufficient cash. Need $100, have $5" }))
    );

    await expect(
      executeTrade({ ticker: "AAPL", quantity: 999, side: "buy" })
    ).rejects.toThrow("Insufficient cash. Need $100, have $5");
  });

  it("raises an ApiError carrying the status code", async () => {
    fetchMock.mockReturnValue(fail(400, JSON.stringify({ detail: "bad ticker" })));

    await expect(
      executeTrade({ ticker: "ZZZ", quantity: 1, side: "buy" })
    ).rejects.toMatchObject({ name: "ApiError", status: 400 });
  });

  it("falls back to the raw body when the error is not JSON", async () => {
    fetchMock.mockReturnValue(fail(500, "Internal Server Error"));

    await expect(
      executeTrade({ ticker: "AAPL", quantity: 1, side: "buy" })
    ).rejects.toThrow("Internal Server Error");
  });
});

describe("addToWatchlist", () => {
  it("POSTs {ticker}", async () => {
    fetchMock.mockReturnValue(ok({ ticker: "PYPL", added_at: "2025-01-01" }));
    await addToWatchlist("PYPL");

    expect(calledPath()).toBe("/api/watchlist");
    expect(JSON.parse(fetchMock.mock.calls[0][1].body)).toEqual({ ticker: "PYPL" });
  });

  it("surfaces a 409 for a duplicate", async () => {
    fetchMock.mockReturnValue(
      fail(409, JSON.stringify({ detail: "AAPL already in watchlist" }))
    );

    await expect(addToWatchlist("AAPL")).rejects.toThrow("AAPL already in watchlist");
  });
});

describe("getPortfolioHistory", () => {
  it("unwraps snapshots", async () => {
    fetchMock.mockReturnValue(
      ok({ snapshots: [{ total_value: 10000, recorded_at: "2025-01-01T00:00:00Z" }] })
    );

    expect(await getPortfolioHistory()).toHaveLength(1);
  });

  it("returns an empty list when there are no snapshots yet", async () => {
    fetchMock.mockReturnValue(ok({}));

    expect(await getPortfolioHistory()).toEqual([]);
  });
});

describe("sendChatMessage", () => {
  it("POSTs {message} and returns the assistant reply", async () => {
    fetchMock.mockReturnValue(
      ok({ message: "You hold AAPL.", trades: [], watchlist_changes: [] })
    );

    const res = await sendChatMessage("how am I doing?");

    expect(calledPath()).toBe("/api/chat");
    expect(JSON.parse(fetchMock.mock.calls[0][1].body)).toEqual({
      message: "how am I doing?",
    });
    expect(res.message.role).toBe("assistant");
    expect(res.message.content).toBe("You hold AAPL.");
  });

  it("surfaces executed trades as actions", async () => {
    fetchMock.mockReturnValue(
      ok({
        message: "Bought.",
        trades: [
          { ticker: "AAPL", side: "buy", quantity: 5, price: 190.5, status: "executed" },
        ],
        watchlist_changes: [],
      })
    );

    const res = await sendChatMessage("buy 5 AAPL");

    expect(res.message.actions?.trades).toEqual([
      expect.objectContaining({ ticker: "AAPL", side: "buy", quantity: 5, price: 190.5 }),
    ]);
    expect(res.message.actions?.errors).toBeUndefined();
  });

  it("separates a rejected trade into errors rather than confirmations", async () => {
    // The backend folds every per-action error into the top-level errors[],
    // so the same text arrives in both places and must not be shown twice.
    fetchMock.mockReturnValue(
      ok({
        message: "I could not do that.",
        trades: [{ ticker: "AAPL", side: "buy", error: "Insufficient cash" }],
        watchlist_changes: [],
        errors: ["Insufficient cash"],
      })
    );

    const res = await sendChatMessage("buy 9999 AAPL");

    expect(res.message.actions?.trades).toBeUndefined();
    expect(res.message.actions?.errors).toEqual(["Insufficient cash"]);
  });

  it("surfaces watchlist changes and their failures without duplicating them", async () => {
    fetchMock.mockReturnValue(
      ok({
        message: "Updated.",
        trades: [],
        watchlist_changes: [
          { ticker: "PYPL", action: "add", status: "done" },
          { ticker: "ZZZZ", action: "remove", error: "ZZZZ is not in the watchlist" },
        ],
        errors: ["ZZZZ is not in the watchlist"],
      })
    );

    const res = await sendChatMessage("watch PYPL");

    expect(res.message.actions?.watchlist_changes).toEqual([
      { ticker: "PYPL", action: "add" },
    ]);
    expect(res.message.actions?.errors).toEqual(["ZZZZ is not in the watchlist"]);
  });

  it("does not double-report an error present both per-action and top-level", async () => {
    fetchMock.mockReturnValue(
      ok({
        message: "Partly done.",
        trades: [
          { ticker: "AAPL", side: "buy", quantity: 1, price: 190, status: "executed" },
          { ticker: "TSLA", side: "buy", error: "Insufficient cash" },
        ],
        watchlist_changes: [{ ticker: "ZZZZ", action: "add", error: "Invalid ticker" }],
        errors: ["Insufficient cash", "Invalid ticker"],
      })
    );

    const res = await sendChatMessage("buy everything");

    expect(res.message.actions?.errors).toEqual([
      "Insufficient cash",
      "Invalid ticker",
    ]);
    expect(res.message.actions?.trades).toHaveLength(1);
    expect(res.message.actions?.trades?.[0].ticker).toBe("AAPL");
    expect(res.message.actions?.watchlist_changes).toBeUndefined();
  });

  it("tolerates a reply with no trades or watchlist_changes keys", async () => {
    fetchMock.mockReturnValue(ok({ message: "Just chatting." }));

    const res = await sendChatMessage("hello");

    expect(res.message.content).toBe("Just chatting.");
    expect(res.message.actions?.trades).toBeUndefined();
    expect(res.message.actions?.watchlist_changes).toBeUndefined();
  });

  it("includes a top-level errors array if the backend sends one", async () => {
    fetchMock.mockReturnValue(
      ok({ message: "Partial.", trades: [], watchlist_changes: [], errors: ["boom"] })
    );

    expect((await sendChatMessage("hi")).message.actions?.errors).toEqual(["boom"]);
  });
});

describe("ApiError", () => {
  it("is an Error with a status", () => {
    const err = new ApiError(400, "nope");

    expect(err).toBeInstanceOf(Error);
    expect(err.status).toBe(400);
    expect(err.message).toBe("nope");
  });
});
