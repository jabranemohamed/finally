import { test, expect } from "@playwright/test";
import { appReady } from "./helpers";

test.describe("Watchlist management", () => {
  test("adds a ticker, which then streams, and removes it again", async ({ page }) => {
    await appReady(page);

    // Not there to begin with.
    await expect(page.getByTestId("watchlist-row-PYPL")).toHaveCount(0);

    await page.getByTestId("watchlist-add-input").fill("PYPL");
    await page.getByTestId("watchlist-add-button").click();

    const row = page.getByTestId("watchlist-row-PYPL");
    await expect(row).toBeVisible();

    // Added tickers must join the live feed, not sit priceless.
    await expect(page.getByTestId("watchlist-price-PYPL")).not.toBeEmpty();

    await page.getByTestId("watchlist-remove-PYPL").click();
    await expect(row).toHaveCount(0);
  });

  test("lowercase input is normalized to an uppercase ticker", async ({ page }) => {
    await appReady(page);
    await page.getByTestId("watchlist-add-input").fill("pypl");
    await page.getByTestId("watchlist-add-button").click();

    await expect(page.getByTestId("watchlist-row-PYPL")).toBeVisible();
    await expect(page.getByTestId("watchlist-ticker-PYPL")).toHaveText("PYPL");

    await page.getByTestId("watchlist-remove-PYPL").click();
    await expect(page.getByTestId("watchlist-row-PYPL")).toHaveCount(0);
  });

  test("a duplicate add is rejected with a visible error", async ({ page }) => {
    await appReady(page);
    await page.getByTestId("watchlist-add-input").fill("AAPL");
    await page.getByTestId("watchlist-add-button").click();

    await expect(page.getByTestId("watchlist-error")).toBeVisible();
    // The original row is untouched.
    await expect(page.getByTestId("watchlist-row-AAPL")).toHaveCount(1);
  });
});
