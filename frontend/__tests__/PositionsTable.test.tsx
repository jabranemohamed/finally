import { render, screen } from "@testing-library/react";
import PositionsTable from "@/components/PositionsTable";
import type { Position } from "@/lib/types";

const mockPositions: Position[] = [
  {
    ticker: "AAPL",
    quantity: 10,
    avg_cost: 180,
    current_price: 190,
    unrealized_pnl: 100,
    pnl_percent: 5.56,
    market_value: 1900,
  },
  {
    ticker: "TSLA",
    quantity: 5,
    avg_cost: 250,
    current_price: 240,
    unrealized_pnl: -50,
    pnl_percent: -4,
    market_value: 1200,
  },
];

describe("PositionsTable", () => {
  it("keeps the container mounted and shows an empty state with no positions", () => {
    render(<PositionsTable positions={[]} />);

    expect(screen.getByTestId("positions-table")).toBeInTheDocument();
    expect(screen.getByTestId("positions-empty")).toHaveTextContent("No open positions");
  });

  it("renders one row per position, keyed by ticker", () => {
    render(<PositionsTable positions={mockPositions} />);

    expect(screen.getByTestId("position-row-AAPL")).toBeInTheDocument();
    expect(screen.getByTestId("position-row-TSLA")).toBeInTheDocument();
    expect(screen.queryByTestId("positions-empty")).not.toBeInTheDocument();
  });

  it("puts each asserted value in its own element", () => {
    render(<PositionsTable positions={mockPositions} />);

    expect(screen.getByTestId("position-quantity-AAPL")).toHaveTextContent("10");
    expect(screen.getByTestId("position-avg-cost-AAPL")).toHaveTextContent("180.00");
    expect(screen.getByTestId("position-current-price-AAPL")).toHaveTextContent("190.00");
    expect(screen.getByTestId("position-pnl-AAPL")).toHaveTextContent("$100.00");
    expect(screen.getByTestId("position-pnl-pct-AAPL")).toHaveTextContent("+5.56%");
  });

  it("renders a losing position with negative values", () => {
    render(<PositionsTable positions={mockPositions} />);

    expect(screen.getByTestId("position-pnl-TSLA")).toHaveTextContent("-$50.00");
    expect(screen.getByTestId("position-pnl-pct-TSLA")).toHaveTextContent("-4.00%");
  });

  it("colours profit green and loss red", () => {
    render(<PositionsTable positions={mockPositions} />);

    expect(screen.getByTestId("position-pnl-AAPL")).toHaveClass("text-gain");
    expect(screen.getByTestId("position-pnl-TSLA")).toHaveClass("text-loss");
  });

  it("trims float noise from fractional share counts", () => {
    render(
      <PositionsTable
        positions={[{ ...mockPositions[0], quantity: 2.5000000000000004 }]}
      />
    );

    expect(screen.getByTestId("position-quantity-AAPL")).toHaveTextContent("2.5");
  });

  it("renders column headers", () => {
    render(<PositionsTable positions={mockPositions} />);

    expect(screen.getByText("Qty")).toBeInTheDocument();
    expect(screen.getByText("Avg Cost")).toBeInTheDocument();
    expect(screen.getByText("P&L")).toBeInTheDocument();
    expect(screen.getByText("P&L%")).toBeInTheDocument();
  });
});
