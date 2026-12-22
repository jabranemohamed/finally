import { render, screen } from "@testing-library/react";
import Header from "@/components/Header";

describe("Header", () => {
  it("renders portfolio value and cash balance in their own elements", () => {
    render(<Header totalValue={12345.67} cashBalance={5000} status="connected" />);

    expect(screen.getByTestId("portfolio-total-value")).toHaveTextContent("$12,345.67");
    expect(screen.getByTestId("cash-balance")).toHaveTextContent("$5,000.00");
  });

  it("renders FinAlly branding", () => {
    render(<Header totalValue={10000} cashBalance={10000} status="connected" />);
    expect(screen.getByText("FinAlly")).toBeInTheDocument();
  });

  it.each([
    ["connected", "Live"],
    ["reconnecting", "Reconnecting..."],
    ["disconnected", "Disconnected"],
  ] as const)("exposes %s on the status dot and labels it %s", (status, label) => {
    render(<Header totalValue={10000} cashBalance={10000} status={status} />);

    expect(screen.getByTestId("connection-status")).toHaveAttribute("data-status", status);
    expect(screen.getByText(label)).toBeInTheDocument();
  });

  it("colours the dot green when connected and red when disconnected", () => {
    const { rerender } = render(
      <Header totalValue={10000} cashBalance={10000} status="connected" />
    );
    expect(screen.getByTestId("connection-status").querySelector("span")).toHaveClass(
      "bg-gain"
    );

    rerender(<Header totalValue={10000} cashBalance={10000} status="disconnected" />);
    expect(screen.getByTestId("connection-status").querySelector("span")).toHaveClass(
      "bg-loss"
    );
  });
});
