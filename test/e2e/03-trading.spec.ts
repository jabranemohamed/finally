import { test, expect } from "@playwright/test";
import { appReady, livePrice, readMoney, trade } from "./helpers";

test.describe("Trading", () => {
  test("buying debits cash by roughly quantity x price and opens a position", async ({ page }) => {
    await appReady(page);

    const cashBefore = await readMoney(page, "cash-balance");
    const price = await livePrice(page, "AAPL");

    await trade(page, "AAPL", "5", "buy");

    await expect(page.getByTestId("position-row-AAPL")).toBeVisible();
    await expect(page.getByTestId("position-quantity-AAPL")).toHaveText("5");

    await expect
      .poll(() => readMoney(page, "cash-balance"))
      .toBeLessThan(cashBefore);

    const cashAfter = await readMoney(page, "cash-balance");
    const spent = cashBefore - cashAfter;
    // Price moves between reading it and the fill, so assert against the
    // observed price with a tolerance rather than an exact figure.
    expect(Math.abs(spent - 5 * price)).toBeLessThan(5 * price * 0.05 + 1);

    // Average cost should sit on the price we actually filled at.
    const avg = await readMoney(page, "position-avg-cost-AAPL");
    expect(Math.abs(avg - price)).toBeLessThan(price * 0.05 + 1);
  });

  test("a partial sell credits cash, shrinks the position and leaves avg cost alone", async ({ page }) => {
    await appReady(page);

    await expect(page.getByTestId("position-row-AAPL")).toBeVisible();
    const cashBefore = await readMoney(page, "cash-balance");
    const avgBefore = await readMoney(page, "position-avg-cost-AAPL");
    const price = await livePrice(page, "AAPL");

    await trade(page, "AAPL", "2", "sell");

    await expect(page.getByTestId("position-quantity-AAPL")).toHaveText("3");
    await expect.poll(() => readMoney(page, "cash-balance")).toBeGreaterThan(cashBefore);

    const credited = (await readMoney(page, "cash-balance")) - cashBefore;
    expect(Math.abs(credited - 2 * price)).toBeLessThan(2 * price * 0.05 + 1);

    // Selling must not re-base average cost.
    expect(await readMoney(page, "position-avg-cost-AAPL")).toBeCloseTo(avgBefore, 2);
  });

  test("selling the remainder removes the position entirely", async ({ page }) => {
    await appReady(page);
    await expect(page.getByTestId("position-row-AAPL")).toBeVisible();

    await trade(page, "AAPL", "3", "sell");

    await expect(page.getByTestId("position-row-AAPL")).toHaveCount(0);
    await expect(page.getByTestId("positions-empty")).toBeVisible();
  });

  test("overselling is refused and surfaces the backend's reason", async ({ page }) => {
    await appReady(page);
    await trade(page, "AAPL", "9999", "sell");

    const error = page.getByTestId("trade-error");
    await expect(error).toBeVisible();
    await expect(error).toContainText(/insufficient/i);
    // Nothing was created.
    await expect(page.getByTestId("position-row-AAPL")).toHaveCount(0);
  });
});
