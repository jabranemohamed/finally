import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import Watchlist from "@/components/Watchlist";
import type { PriceMap, PriceUpdate, WatchlistItem } from "@/lib/types";
import * as api from "@/lib/api";

jest.mock("@/lib/api", () => ({
  addToWatchlist: jest.fn(),
  removeFromWatchlist: jest.fn(),
}));

const mockedApi = api as jest.Mocked<typeof api>;

const items: WatchlistItem[] = [{ ticker: "AAPL" }, { ticker: "GOOGL" }];

function priceMap(
  entries: Record<string, Partial<PriceUpdate> & { price: number }>
): PriceMap {
  const out: PriceMap = {};
  for (const [ticker, v] of Object.entries(entries)) {
    out[ticker] = {
      ticker,
      price: v.price,
      previous_price: v.previous_price ?? v.price,
      timestamp: v.timestamp ?? 0,
      change: v.change ?? 0,
      change_percent: v.change_percent ?? 0,
      direction: v.direction ?? "flat",
    };
  }
  return out;
}

function renderWatchlist(props: Partial<React.ComponentProps<typeof Watchlist>> = {}) {
  const onRefresh = jest.fn();
  const onSelectTicker = jest.fn();
  const utils = render(
    <Watchlist
      items={items}
      prices={{}}
      getHistory={() => []}
      selectedTicker={null}
      onSelectTicker={onSelectTicker}
      onRefresh={onRefresh}
      {...props}
    />
  );
  return { ...utils, onRefresh, onSelectTicker };
}

describe("Watchlist rendering", () => {
  it("renders a row per ticker with price and change in their own cells", () => {
    renderWatchlist({
      prices: priceMap({
        AAPL: { price: 190.5, change_percent: 1.25, direction: "up" },
      }),
    });

    expect(screen.getByTestId("watchlist-row-AAPL")).toHaveAttribute(
      "data-ticker",
      "AAPL"
    );
    expect(screen.getByTestId("watchlist-price-AAPL")).toHaveTextContent("190.50");
    expect(screen.getByTestId("watchlist-change-AAPL")).toHaveTextContent("+1.25%");
  });

  it("prefers the live stream price over the value from the REST poll", () => {
    renderWatchlist({
      items: [{ ticker: "AAPL", price: 100 }],
      prices: priceMap({ AAPL: { price: 222.22 } }),
    });

    expect(screen.getByTestId("watchlist-price-AAPL")).toHaveTextContent("222.22");
  });

  it("falls back to the polled price before any stream data arrives", () => {
    renderWatchlist({ items: [{ ticker: "AAPL", price: 100 }], prices: {} });

    expect(screen.getByTestId("watchlist-price-AAPL")).toHaveTextContent("100.00");
  });

  it("renders a sparkline cell for each ticker", () => {
    renderWatchlist({ getHistory: () => [100, 101, 102] });

    expect(
      screen.getByTestId("watchlist-sparkline-AAPL").querySelector("polyline")
    ).toBeInTheDocument();
  });

  it("selects a ticker when its row is clicked", () => {
    const { onSelectTicker } = renderWatchlist();

    fireEvent.click(screen.getByTestId("watchlist-row-GOOGL"));

    expect(onSelectTicker).toHaveBeenCalledWith("GOOGL");
  });
});

describe("Watchlist price flash", () => {
  beforeEach(() => jest.useFakeTimers());
  afterEach(() => {
    jest.runOnlyPendingTimers();
    jest.useRealTimers();
  });

  it("flashes green on an uptick and clears the class after the animation", () => {
    const { rerender } = render(
      <Watchlist
        items={items}
        prices={priceMap({ AAPL: { price: 100 } })}
        getHistory={() => []}
        selectedTicker={null}
        onSelectTicker={jest.fn()}
        onRefresh={jest.fn()}
      />
    );

    const row = screen.getByTestId("watchlist-row-AAPL");
    // First render only records a baseline - nothing to compare against yet.
    expect(row).not.toHaveClass("price-flash-up");

    rerender(
      <Watchlist
        items={items}
        prices={priceMap({ AAPL: { price: 101 } })}
        getHistory={() => []}
        selectedTicker={null}
        onSelectTicker={jest.fn()}
        onRefresh={jest.fn()}
      />
    );

    expect(row).toHaveClass("price-flash-up");

    act(() => {
      jest.advanceTimersByTime(500);
    });

    expect(row).not.toHaveClass("price-flash-up");
  });

  it("flashes red on a downtick", () => {
    const props = {
      items,
      getHistory: () => [],
      selectedTicker: null,
      onSelectTicker: jest.fn(),
      onRefresh: jest.fn(),
    };
    const { rerender } = render(
      <Watchlist {...props} prices={priceMap({ AAPL: { price: 100 } })} />
    );

    rerender(<Watchlist {...props} prices={priceMap({ AAPL: { price: 99 } })} />);

    const row = screen.getByTestId("watchlist-row-AAPL");
    expect(row).toHaveClass("price-flash-down");
    expect(row).not.toHaveClass("price-flash-up");
  });

  it("does not flash when the price is unchanged", () => {
    const props = {
      items,
      getHistory: () => [],
      selectedTicker: null,
      onSelectTicker: jest.fn(),
      onRefresh: jest.fn(),
    };
    const { rerender } = render(
      <Watchlist {...props} prices={priceMap({ AAPL: { price: 100 } })} />
    );

    rerender(<Watchlist {...props} prices={priceMap({ AAPL: { price: 100 } })} />);

    const row = screen.getByTestId("watchlist-row-AAPL");
    expect(row).not.toHaveClass("price-flash-up");
    expect(row).not.toHaveClass("price-flash-down");
  });

  it("does not leave timers behind when unmounted mid-flash", () => {
    const props = {
      items,
      getHistory: () => [],
      selectedTicker: null,
      onSelectTicker: jest.fn(),
      onRefresh: jest.fn(),
    };
    const { rerender, unmount } = render(
      <Watchlist {...props} prices={priceMap({ AAPL: { price: 100 } })} />
    );
    rerender(<Watchlist {...props} prices={priceMap({ AAPL: { price: 101 } })} />);

    expect(jest.getTimerCount()).toBeGreaterThan(0);
    unmount();
    expect(jest.getTimerCount()).toBe(0);
  });
});

describe("Watchlist add and remove", () => {
  beforeEach(() => jest.clearAllMocks());

  it("adds a ticker, uppercased, and refreshes", async () => {
    mockedApi.addToWatchlist.mockResolvedValue(undefined);
    const { onRefresh } = renderWatchlist();

    fireEvent.change(screen.getByTestId("watchlist-add-input"), {
      target: { value: "pypl" },
    });
    fireEvent.click(screen.getByTestId("watchlist-add-button"));

    await waitFor(() => expect(mockedApi.addToWatchlist).toHaveBeenCalledWith("PYPL"));
    await waitFor(() => expect(onRefresh).toHaveBeenCalled());
    expect(screen.getByTestId("watchlist-add-input")).toHaveValue("");
  });

  it("adds on Enter", async () => {
    mockedApi.addToWatchlist.mockResolvedValue(undefined);
    renderWatchlist();

    const input = screen.getByTestId("watchlist-add-input");
    fireEvent.change(input, { target: { value: "NFLX" } });
    fireEvent.keyDown(input, { key: "Enter" });

    await waitFor(() => expect(mockedApi.addToWatchlist).toHaveBeenCalledWith("NFLX"));
  });

  it("ignores an empty add", () => {
    renderWatchlist();

    fireEvent.click(screen.getByTestId("watchlist-add-button"));

    expect(mockedApi.addToWatchlist).not.toHaveBeenCalled();
  });

  it("surfaces an add failure instead of swallowing it", async () => {
    mockedApi.addToWatchlist.mockRejectedValue(new Error("AAPL already in watchlist"));
    const { onRefresh } = renderWatchlist();

    fireEvent.change(screen.getByTestId("watchlist-add-input"), {
      target: { value: "AAPL" },
    });
    fireEvent.click(screen.getByTestId("watchlist-add-button"));

    expect(await screen.findByTestId("watchlist-error")).toHaveTextContent(
      "AAPL already in watchlist"
    );
    expect(onRefresh).not.toHaveBeenCalled();
  });

  it("shows the backend's invalid-ticker detail verbatim", async () => {
    mockedApi.addToWatchlist.mockRejectedValue(new Error("Invalid ticker: '123!'"));
    renderWatchlist();

    fireEvent.change(screen.getByTestId("watchlist-add-input"), {
      target: { value: "123!" },
    });
    fireEvent.click(screen.getByTestId("watchlist-add-button"));

    expect(await screen.findByTestId("watchlist-error")).toHaveTextContent(
      "Invalid ticker: '123!'"
    );
  });

  it("removes a ticker and refreshes", async () => {
    mockedApi.removeFromWatchlist.mockResolvedValue(undefined);
    const { onRefresh } = renderWatchlist();

    fireEvent.click(screen.getByTestId("watchlist-remove-GOOGL"));

    await waitFor(() =>
      expect(mockedApi.removeFromWatchlist).toHaveBeenCalledWith("GOOGL")
    );
    await waitFor(() => expect(onRefresh).toHaveBeenCalled());
  });

  it("does not select the row when its remove button is clicked", async () => {
    mockedApi.removeFromWatchlist.mockResolvedValue(undefined);
    const { onSelectTicker } = renderWatchlist();

    fireEvent.click(screen.getByTestId("watchlist-remove-GOOGL"));

    await waitFor(() => expect(mockedApi.removeFromWatchlist).toHaveBeenCalled());
    expect(onSelectTicker).not.toHaveBeenCalled();
  });

  it("surfaces a remove failure", async () => {
    mockedApi.removeFromWatchlist.mockRejectedValue(new Error("GOOGL not in watchlist"));
    renderWatchlist();

    fireEvent.click(screen.getByTestId("watchlist-remove-GOOGL"));

    expect(await screen.findByTestId("watchlist-error")).toHaveTextContent(
      "GOOGL not in watchlist"
    );
  });
});
