import { test, expect } from "@playwright/test";
import { appReady } from "./helpers";

const DEFAULT_TICKERS = [
  "AAPL", "GOOGL", "MSFT", "AMZN", "TSLA", "NVDA", "META", "JPM", "V", "NFLX",
];

// Runs first, against a freshly seeded database.
test.describe("Fresh start", () => {
  test("default watchlist shows all ten seeded tickers", async ({ page }) => {
    await appReady(page);
    await expect(page.getByTestId("watchlist")).toBeVisible();
    for (const ticker of DEFAULT_TICKERS) {
      await expect(page.getByTestId(`watchlist-row-${ticker}`)).toBeVisible();
    }
  });

  test("starts with exactly $10,000.00 and no open positions", async ({ page }) => {
    await appReady(page);
    await expect(page.getByTestId("cash-balance")).toHaveText("$10,000.00");
    await expect(page.getByTestId("portfolio-total-value")).toHaveText("$10,000.00");
    await expect(page.getByTestId("positions-empty")).toBeVisible();
  });

  test("prices actually stream — a value changes, not merely renders", async ({ page }) => {
    await appReady(page);
    const cell = page.getByTestId("watchlist-price-AAPL");
    await expect(cell).not.toBeEmpty();
    const first = await cell.textContent();
    // The simulator ticks every ~500ms; any single differing observation proves the stream.
    await expect
      .poll(() => cell.textContent(), { timeout: 30_000, intervals: [250] })
      .not.toBe(first);
  });

  test("connection indicator reports a live stream", async ({ page }) => {
    await page.goto("/");
    await expect(page.getByTestId("connection-status")).toHaveAttribute(
      "data-status", "connected", { timeout: 20_000 },
    );
  });
});
