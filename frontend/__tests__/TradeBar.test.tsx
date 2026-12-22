import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import TradeBar from "@/components/TradeBar";
import * as api from "@/lib/api";
import type { PriceMap, TradeResponse } from "@/lib/types";

jest.mock("@/lib/api", () => ({
  executeTrade: jest.fn(),
}));

const mockedApi = api as jest.Mocked<typeof api>;

const prices: PriceMap = {
  AAPL: {
    ticker: "AAPL",
    price: 190.5,
    previous_price: 190,
    timestamp: 0,
    change: 0.5,
    change_percent: 0.26,
    direction: "up",
  },
};

function fill(ticker: string, qty: string) {
  fireEvent.change(screen.getByTestId("trade-ticker-input"), {
    target: { value: ticker },
  });
  fireEvent.change(screen.getByTestId("trade-quantity-input"), {
    target: { value: qty },
  });
}

function trade(overrides: Partial<TradeResponse> = {}): TradeResponse {
  return {
    id: "t1",
    ticker: "AAPL",
    side: "buy",
    quantity: 5,
    price: 190.5,
    executed_at: new Date().toISOString(),
    ...overrides,
  };
}

describe("TradeBar", () => {
  beforeEach(() => jest.clearAllMocks());

  it("renders its inputs and both buttons", () => {
    render(<TradeBar prices={prices} onTradeExecuted={jest.fn()} />);

    expect(screen.getByTestId("trade-bar")).toBeInTheDocument();
    expect(screen.getByTestId("trade-ticker-input")).toBeInTheDocument();
    expect(screen.getByTestId("trade-quantity-input")).toBeInTheDocument();
    expect(screen.getByTestId("trade-buy-button")).toBeInTheDocument();
    expect(screen.getByTestId("trade-sell-button")).toBeInTheDocument();
  });

  it("shows the live price once a known ticker is typed", () => {
    render(<TradeBar prices={prices} onTradeExecuted={jest.fn()} />);

    expect(screen.queryByTestId("trade-current-price")).not.toBeInTheDocument();

    fireEvent.change(screen.getByTestId("trade-ticker-input"), {
      target: { value: "aapl" },
    });

    expect(screen.getByTestId("trade-current-price")).toHaveTextContent("190.50");
  });

  it("submits a buy with an uppercased ticker and numeric quantity", async () => {
    mockedApi.executeTrade.mockResolvedValue(trade());
    const onTradeExecuted = jest.fn();
    render(<TradeBar prices={prices} onTradeExecuted={onTradeExecuted} />);

    fill("aapl", "5");
    fireEvent.click(screen.getByTestId("trade-buy-button"));

    await waitFor(() =>
      expect(mockedApi.executeTrade).toHaveBeenCalledWith({
        ticker: "AAPL",
        quantity: 5,
        side: "buy",
      })
    );
    await waitFor(() => expect(onTradeExecuted).toHaveBeenCalled());
  });

  it("submits a sell", async () => {
    mockedApi.executeTrade.mockResolvedValue(trade({ side: "sell" }));
    render(<TradeBar prices={prices} onTradeExecuted={jest.fn()} />);

    fill("AAPL", "2");
    fireEvent.click(screen.getByTestId("trade-sell-button"));

    await waitFor(() =>
      expect(mockedApi.executeTrade).toHaveBeenCalledWith({
        ticker: "AAPL",
        quantity: 2,
        side: "sell",
      })
    );
  });

  it("confirms the fill and clears the form", async () => {
    mockedApi.executeTrade.mockResolvedValue(trade());
    render(<TradeBar prices={prices} onTradeExecuted={jest.fn()} />);

    fill("AAPL", "5");
    fireEvent.click(screen.getByTestId("trade-buy-button"));

    expect(await screen.findByTestId("trade-status")).toHaveTextContent(
      "BUY 5 AAPL @ 190.50"
    );
    expect(screen.getByTestId("trade-ticker-input")).toHaveValue("");
    expect(screen.getByTestId("trade-quantity-input")).toHaveValue(null);
  });

  it.each([
    ["", "5"],
    ["AAPL", ""],
    ["AAPL", "0"],
    ["AAPL", "-3"],
  ])("rejects ticker=%p quantity=%p without calling the API", async (t, q) => {
    render(<TradeBar prices={prices} onTradeExecuted={jest.fn()} />);

    fill(t, q);
    fireEvent.click(screen.getByTestId("trade-buy-button"));

    expect(await screen.findByTestId("trade-error")).toHaveTextContent(
      "Enter a valid ticker and quantity"
    );
    expect(mockedApi.executeTrade).not.toHaveBeenCalled();
  });

  it("shows the backend's rejection message", async () => {
    mockedApi.executeTrade.mockRejectedValue(
      new Error("Insufficient cash. Need $5000.00, have $100.00")
    );
    const onTradeExecuted = jest.fn();
    render(<TradeBar prices={prices} onTradeExecuted={onTradeExecuted} />);

    fill("AAPL", "500");
    fireEvent.click(screen.getByTestId("trade-buy-button"));

    expect(await screen.findByTestId("trade-error")).toHaveTextContent(
      "Insufficient cash. Need $5000.00, have $100.00"
    );
    expect(onTradeExecuted).not.toHaveBeenCalled();
    expect(screen.queryByTestId("trade-status")).not.toBeInTheDocument();
  });

  it("clears a previous error once a later trade succeeds", async () => {
    mockedApi.executeTrade.mockRejectedValueOnce(new Error("Insufficient shares"));
    render(<TradeBar prices={prices} onTradeExecuted={jest.fn()} />);

    fill("AAPL", "999");
    fireEvent.click(screen.getByTestId("trade-sell-button"));
    expect(await screen.findByTestId("trade-error")).toBeInTheDocument();

    mockedApi.executeTrade.mockResolvedValueOnce(trade());
    fill("AAPL", "5");
    fireEvent.click(screen.getByTestId("trade-buy-button"));

    await waitFor(() =>
      expect(screen.queryByTestId("trade-error")).not.toBeInTheDocument()
    );
    expect(screen.getByTestId("trade-status")).toBeInTheDocument();
  });

  it("disables both buttons while a trade is in flight", async () => {
    let resolve!: (v: TradeResponse) => void;
    mockedApi.executeTrade.mockReturnValue(
      new Promise<TradeResponse>((r) => {
        resolve = r;
      })
    );
    render(<TradeBar prices={prices} onTradeExecuted={jest.fn()} />);

    fill("AAPL", "5");
    fireEvent.click(screen.getByTestId("trade-buy-button"));

    await waitFor(() => expect(screen.getByTestId("trade-buy-button")).toBeDisabled());
    expect(screen.getByTestId("trade-sell-button")).toBeDisabled();

    resolve(trade());

    await waitFor(() =>
      expect(screen.getByTestId("trade-buy-button")).not.toBeDisabled()
    );
    expect(mockedApi.executeTrade).toHaveBeenCalledTimes(1);
  });
});
