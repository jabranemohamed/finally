import { test, expect } from "@playwright/test";
import { appReady } from "./helpers";

// Runs with LLM_MOCK=true: deterministic responses, no OpenRouter call.
test.describe("AI chat assistant", () => {
  test("a message gets an assistant reply", async ({ page }) => {
    await appReady(page);

    await page.getByTestId("chat-input").fill("How is my portfolio doing?");
    await page.getByTestId("chat-send-button").click();

    await expect(page.getByTestId("chat-message-user").last()).toContainText(
      "How is my portfolio doing?",
    );
    await expect(page.getByTestId("chat-message-assistant").last()).toBeVisible();
    await expect(page.getByTestId("chat-message-assistant").last()).not.toBeEmpty();
    // The loading indicator must clear once the reply lands.
    await expect(page.getByTestId("chat-loading")).toHaveCount(0);
  });

  test("a trade asked for in chat executes and shows inline", async ({ page }) => {
    await appReady(page);

    const before = await page.getByTestId("chat-action-trade").count();

    await page.getByTestId("chat-input").fill("buy 3 shares of GOOGL");
    await page.getByTestId("chat-send-button").click();

    // Inline confirmation in the conversation...
    await expect
      .poll(() => page.getByTestId("chat-action-trade").count(), { timeout: 30_000 })
      .toBeGreaterThan(before);

    // ...and the trade really happened, visible in the portfolio.
    await expect(page.getByTestId("position-row-GOOGL")).toBeVisible();
    await expect(page.getByTestId("position-quantity-GOOGL")).toHaveText("3");
  });

  test("a watchlist change asked for in chat is applied", async ({ page }) => {
    await appReady(page);

    await page.getByTestId("chat-input").fill("add PYPL to my watchlist");
    await page.getByTestId("chat-send-button").click();

    await expect(page.getByTestId("chat-action-watchlist").last()).toBeVisible({ timeout: 30_000 });
    await expect(page.getByTestId("watchlist-row-PYPL")).toBeVisible();
  });
});
