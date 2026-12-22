# Test ID Contract

A contract between `frontend-engineer` (who adds these attributes) and
`integration-tester` (who selects on them). Neither side changes a name without telling
the other in the same change.

**Status:** implemented. Every ID below is present in `frontend/components/**` and
`frontend/app/page.tsx` and was verified in the production build output
(`frontend/out/index.html`) on the static shell, and in unit tests for the
data-driven rows.

## Rules

- Every element the E2E suite targets has a `data-testid`.
- Per-row and per-item IDs are suffixed with the uppercase ticker:
  `watchlist-row-AAPL`, `position-row-NVDA`.
- A value the tests assert on lives in its own element, so the assertion reads one
  number and not a whole row of concatenated text.
- Names are kebab-case and describe the thing, not its styling.
- **Panel containers are always mounted**, including when the panel is empty, so a test
  can wait on the container and then assert on either the rows or the empty state.
  Empty states are separate IDs (`positions-empty`, `heatmap-empty`, `pnl-chart-empty`).

## Header

| Test ID | Element |
|---|---|
| `header` | Header container |
| `portfolio-total-value` | Live total portfolio value, e.g. `$10,000.00`. Recomputed from the SSE stream between REST polls, so it moves with the ticks. |
| `cash-balance` | Cash balance, e.g. `$10,000.00` |
| `connection-status` | Status dot container; `data-status` = `connected` \| `reconnecting` \| `disconnected`. Visible labels are `Live`, `Reconnecting...`, `Disconnected`. Starts at `reconnecting` until the stream opens. |

## Watchlist

| Test ID | Element |
|---|---|
| `watchlist` | Panel container |
| `watchlist-row-{TICKER}` | One row; carries `data-ticker`. Clicking it selects the main chart. |
| `watchlist-ticker-{TICKER}` | Ticker symbol cell |
| `watchlist-price-{TICKER}` | Current price cell, 2dp, no currency symbol (e.g. `190.50`) |
| `watchlist-change-{TICKER}` | Change % cell, signed (e.g. `+1.25%`) |
| `watchlist-sparkline-{TICKER}` | Sparkline cell. Contains an `svg > polyline` once at least 2 ticks have arrived; empty before that, which is expected — history accumulates client-side from page load. |
| `watchlist-add-input` | Add-ticker text input |
| `watchlist-add-button` | Add-ticker submit |
| `watchlist-remove-{TICKER}` | Per-row remove control |
| `watchlist-error` | **Added.** Add/remove failure message (e.g. a 409 duplicate). Only in the DOM when there is an error. |

Price flash: on a change, the **row** gets `price-flash-up` or `price-flash-down` for
500ms, then the class is removed. Assert on the class if you need to test the flash.

## Main chart

| Test ID | Element |
|---|---|
| `price-chart` | Chart container; `data-ticker` is the selected ticker, or `""` when nothing is selected yet |
| `price-chart-title` | Selected ticker label, `"{TICKER} -- Price Chart"`, or `"Price Chart"` when nothing is selected |

## Positions table

| Test ID | Element |
|---|---|
| `positions-table` | Panel container. **Always present**, including when there are no positions. |
| `positions-empty` | Shown inside the container when there are no positions (`No open positions`) |
| `position-row-{TICKER}` | One row; carries `data-ticker` |
| `position-quantity-{TICKER}` | Quantity, trimmed of float noise (e.g. `2.5`, `10`) |
| `position-avg-cost-{TICKER}` | Average cost, 2dp, no currency symbol |
| `position-current-price-{TICKER}` | Current price, 2dp, no currency symbol |
| `position-pnl-{TICKER}` | Unrealized P&L, currency-formatted (e.g. `$100.00`, `-$50.00`) |
| `position-pnl-pct-{TICKER}` | P&L %, signed (e.g. `+5.56%`) |

## Portfolio heatmap

| Test ID | Element |
|---|---|
| `portfolio-heatmap` | Treemap container. **Always present**, including when empty. |
| `heatmap-empty` | **Added.** Shown inside the container when there are no positions (`No positions to display`) |
| `heatmap-tile-{TICKER}` | One position tile; carries `data-ticker` and `data-pnl-direction` = `profit` \| `loss` \| `flat`. Tile size comes from portfolio weight via inline `flex-basis` / `flex-grow`. |

## P&L chart

| Test ID | Element |
|---|---|
| `pnl-chart` | Chart container. **Always present.** |
| `pnl-chart-empty` | Shown while there are **fewer than two** snapshots — a line needs two points. Not only "before any snapshot exists". |

## Trade bar

| Test ID | Element |
|---|---|
| `trade-bar` | Container |
| `trade-ticker-input` | Ticker field (also `aria-label="Ticker"`, placeholder `Ticker`) |
| `trade-quantity-input` | Quantity field (also `aria-label="Quantity"`, placeholder `Qty`) |
| `trade-buy-button` | Buy. Disabled while a trade is in flight. |
| `trade-sell-button` | Sell. Disabled while a trade is in flight. |
| `trade-error` | Validation / rejection message. Carries the backend's `detail` text verbatim (e.g. `Insufficient cash. Need $5000.00, have $100.00`). Only in the DOM when there is an error. |
| `trade-status` | **Added.** Success confirmation, `"{SIDE} {qty} {TICKER} @ {price}"`, e.g. `BUY 5 AAPL @ 190.50`. Mutually exclusive with `trade-error`. |
| `trade-current-price` | **Added.** Live price hint, shown only once the typed ticker has a streamed price |

## Chat panel

| Test ID | Element |
|---|---|
| `chat-panel` | Container |
| `chat-messages` | Scrolling history |
| `chat-message-user` | A user message (several); also carries `data-role="user"` |
| `chat-message-assistant` | An assistant message (several); also carries `data-role="assistant"` |
| `chat-action-trade` | Inline executed-trade confirmation (one per trade) |
| `chat-action-watchlist` | Inline watchlist-change confirmation (one per change) |
| `chat-action-error` | **Added.** Inline rejected-action message (e.g. an LLM trade that failed validation) |
| `chat-input` | Message input. Disabled while awaiting the LLM. |
| `chat-send-button` | Send. Disabled while awaiting the LLM or when the input is empty. |
| `chat-loading` | Loading indicator while awaiting the LLM (`Thinking...`) |
| `chat-toggle` | **Added.** Collapse/expand control. When collapsed, the message list and input are unmounted. |

## Changes made in this run

Everything in the original target list was implemented under its original name. The
following were **added** (none renamed, none removed):

`watchlist-error`, `heatmap-empty`, `trade-status`, `trade-current-price`,
`chat-action-error`, `chat-toggle`.

Two descriptions were corrected to match the real UI:

- `positions-table` and `portfolio-heatmap` are always mounted, with a separate empty
  state inside, rather than being replaced by an empty-state element.
- `pnl-chart-empty` shows below **two** snapshots, not only at zero.
