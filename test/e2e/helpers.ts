import { Page, expect } from "@playwright/test";

/** "$8,097.90" -> 8097.9 ; "190.21" -> 190.21 */
export function money(text: string | null): number {
  if (text === null) throw new Error("expected text, got null");
  const n = Number(text.replace(/[$,%\s]/g, ""));
  if (Number.isNaN(n)) throw new Error(`not numeric: ${JSON.stringify(text)}`);
  return n;
}

export async function readMoney(page: Page, testId: string): Promise<number> {
  const el = page.getByTestId(testId);
  await expect(el).not.toBeEmpty();
  return money(await el.textContent());
}

/** Wait until the app has a streamed price for this ticker, and return it. */
export async function livePrice(page: Page, ticker: string): Promise<number> {
  const cell = page.getByTestId(`watchlist-price-${ticker}`);
  await expect(cell).not.toBeEmpty();
  return money(await cell.textContent());
}

/** Market order through the trade bar. */
export async function trade(page: Page, ticker: string, qty: string, side: "buy" | "sell") {
  await page.getByTestId("trade-ticker-input").fill(ticker);
  await page.getByTestId("trade-quantity-input").fill(qty);
  await page.getByTestId(side === "buy" ? "trade-buy-button" : "trade-sell-button").click();
}

export async function appReady(page: Page) {
  await page.goto("/");
  await expect(page.getByTestId("header")).toBeVisible();
  await expect(page.getByTestId("connection-status")).toHaveAttribute("data-status", "connected");
}
