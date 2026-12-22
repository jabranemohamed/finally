import { test, expect } from "@playwright/test";
import { appReady } from "./helpers";

test.describe("SSE resilience", () => {
  test("drops to a non-connected state offline and recovers when the network returns", async ({ page }) => {
    await appReady(page);
    const status = page.getByTestId("connection-status");
    await expect(status).toHaveAttribute("data-status", "connected");

    await page.context().setOffline(true);
    await expect(status).toHaveAttribute("data-status", /reconnecting|disconnected/, {
      timeout: 30_000,
    });

    await page.context().setOffline(false);
    // EventSource retries on its own; the UI must follow it back to connected.
    await expect(status).toHaveAttribute("data-status", "connected", { timeout: 45_000 });
  });

  test("prices resume streaming after the reconnect", async ({ page }) => {
    await appReady(page);
    const cell = page.getByTestId("watchlist-price-AAPL");
    await expect(cell).not.toBeEmpty();

    await page.context().setOffline(true);
    await page.waitForFunction(
      () => document.querySelector('[data-testid="connection-status"]')
        ?.getAttribute("data-status") !== "connected",
      null, { timeout: 30_000 },
    );
    await page.context().setOffline(false);

    await expect(page.getByTestId("connection-status")).toHaveAttribute(
      "data-status", "connected", { timeout: 45_000 },
    );

    const resumed = await cell.textContent();
    await expect.poll(() => cell.textContent(), { timeout: 30_000, intervals: [250] })
      .not.toBe(resumed);
  });
});
