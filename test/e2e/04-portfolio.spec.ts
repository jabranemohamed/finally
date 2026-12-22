import { test, expect } from "@playwright/test";
import { appReady, trade } from "./helpers";

test.describe("Portfolio visualization", () => {
  test("heatmap renders a tile per position, coloured by P&L direction", async ({ page }) => {
    await appReady(page);

    await expect(page.getByTestId("portfolio-heatmap")).toBeVisible();
    await expect(page.getByTestId("heatmap-empty")).toBeVisible();

    await trade(page, "MSFT", "2", "buy");
    await trade(page, "NVDA", "1", "buy");

    await expect(page.getByTestId("heatmap-empty")).toHaveCount(0);

    for (const ticker of ["MSFT", "NVDA"]) {
      const tile = page.getByTestId(`heatmap-tile-${ticker}`);
      await expect(tile).toBeVisible();
      // The colour contract: every tile declares which way it is running.
      await expect(tile).toHaveAttribute("data-pnl-direction", /^(profit|loss|flat)$/);
    }
  });

  test("positions table reports the live figures for each holding", async ({ page }) => {
    await appReady(page);

    await expect(page.getByTestId("position-row-MSFT")).toBeVisible();
    await expect(page.getByTestId("position-quantity-MSFT")).toHaveText("2");

    for (const id of [
      "position-avg-cost-MSFT",
      "position-current-price-MSFT",
      "position-pnl-MSFT",
      "position-pnl-pct-MSFT",
    ]) {
      await expect(page.getByTestId(id)).not.toBeEmpty();
    }
  });

  test("P&L chart accumulates snapshots over time", async ({ page }) => {
    await appReady(page);
    await expect(page.getByTestId("pnl-chart")).toBeVisible();
    // Trades above each write a snapshot, so the chart must leave its empty state.
    await expect(page.getByTestId("pnl-chart-empty")).toHaveCount(0, { timeout: 40_000 });
  });

  test("clicking a watchlist row selects it in the main chart", async ({ page }) => {
    await appReady(page);
    await page.getByTestId("watchlist-ticker-TSLA").click();
    await expect(page.getByTestId("price-chart")).toHaveAttribute("data-ticker", "TSLA");
    await expect(page.getByTestId("price-chart-title")).toContainText("TSLA");
  });
});
