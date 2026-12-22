import { render, screen } from "@testing-library/react";
import PortfolioHeatmap from "@/components/PortfolioHeatmap";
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
    ticker: "GOOGL",
    quantity: 5,
    avg_cost: 170,
    current_price: 165,
    unrealized_pnl: -25,
    pnl_percent: -2.94,
    market_value: 825,
  },
];

describe("PortfolioHeatmap", () => {
  it("keeps the container mounted and shows an empty state with no positions", () => {
    render(<PortfolioHeatmap positions={[]} />);

    expect(screen.getByTestId("portfolio-heatmap")).toBeInTheDocument();
    expect(screen.getByText("No positions to display")).toBeInTheDocument();
  });

  it("renders one tile per position", () => {
    render(<PortfolioHeatmap positions={mockPositions} />);

    expect(screen.getByTestId("heatmap-tile-AAPL")).toBeInTheDocument();
    expect(screen.getByTestId("heatmap-tile-GOOGL")).toBeInTheDocument();
  });

  it("marks tiles as profit or loss", () => {
    render(<PortfolioHeatmap positions={mockPositions} />);

    expect(screen.getByTestId("heatmap-tile-AAPL")).toHaveAttribute(
      "data-pnl-direction",
      "profit"
    );
    expect(screen.getByTestId("heatmap-tile-GOOGL")).toHaveAttribute(
      "data-pnl-direction",
      "loss"
    );
  });

  it("marks a break-even position as flat", () => {
    render(
      <PortfolioHeatmap
        positions={[{ ...mockPositions[0], unrealized_pnl: 0, pnl_percent: 0 }]}
      />
    );

    expect(screen.getByTestId("heatmap-tile-AAPL")).toHaveAttribute(
      "data-pnl-direction",
      "flat"
    );
  });

  it("sizes tiles by portfolio weight", () => {
    render(<PortfolioHeatmap positions={mockPositions} />);

    // AAPL is 1900 / 2725 of the book, GOOGL is 825 / 2725.
    const aapl = screen.getByTestId("heatmap-tile-AAPL");
    const googl = screen.getByTestId("heatmap-tile-GOOGL");

    const basis = (el: HTMLElement) => parseFloat(el.style.flexBasis);
    expect(basis(aapl)).toBeGreaterThan(basis(googl));
    expect(basis(aapl)).toBeCloseTo((1900 / 2725) * 100, 1);
  });

  it("renders P&L percentages", () => {
    render(<PortfolioHeatmap positions={mockPositions} />);

    expect(screen.getByTestId("heatmap-tile-AAPL")).toHaveTextContent("+5.56%");
    expect(screen.getByTestId("heatmap-tile-GOOGL")).toHaveTextContent("-2.94%");
  });
});
