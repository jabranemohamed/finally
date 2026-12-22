import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import ChatPanel from "@/components/ChatPanel";
import * as api from "@/lib/api";
import type { ChatResponse } from "@/lib/types";

jest.mock("@/lib/api", () => ({
  sendChatMessage: jest.fn(),
  uid: (() => {
    let n = 0;
    return () => `test-id-${n++}`;
  })(),
}));

const mockedApi = api as jest.Mocked<typeof api>;

function assistantReply(
  content: string,
  actions?: ChatResponse["message"]["actions"]
): ChatResponse {
  return {
    message: {
      id: "assistant-1",
      role: "assistant",
      content,
      actions,
      created_at: new Date().toISOString(),
    },
  };
}

function send(text: string) {
  fireEvent.change(screen.getByTestId("chat-input"), { target: { value: text } });
  fireEvent.click(screen.getByTestId("chat-send-button"));
}

describe("ChatPanel", () => {
  beforeEach(() => jest.clearAllMocks());

  it("renders the panel with its input and send button", () => {
    render(<ChatPanel onTradeExecuted={jest.fn()} />);

    expect(screen.getByTestId("chat-panel")).toBeInTheDocument();
    expect(screen.getByTestId("chat-messages")).toBeInTheDocument();
    expect(screen.getByTestId("chat-input")).toBeInTheDocument();
    expect(screen.getByTestId("chat-send-button")).toBeInTheDocument();
  });

  it("renders the user message and then the assistant reply", async () => {
    mockedApi.sendChatMessage.mockResolvedValue(assistantReply("You hold AAPL."));
    render(<ChatPanel onTradeExecuted={jest.fn()} />);

    send("how is my portfolio?");

    expect(screen.getByTestId("chat-message-user")).toHaveTextContent(
      "how is my portfolio?"
    );
    expect(await screen.findByTestId("chat-message-assistant")).toHaveTextContent(
      "You hold AAPL."
    );
  });

  it("shows a loading indicator while awaiting the LLM and hides it after", async () => {
    let resolve!: (v: ChatResponse) => void;
    mockedApi.sendChatMessage.mockReturnValue(
      new Promise<ChatResponse>((r) => {
        resolve = r;
      })
    );
    render(<ChatPanel onTradeExecuted={jest.fn()} />);

    send("hello");

    expect(await screen.findByTestId("chat-loading")).toBeInTheDocument();
    expect(screen.getByTestId("chat-input")).toBeDisabled();

    resolve(assistantReply("Hi."));

    await waitFor(() =>
      expect(screen.queryByTestId("chat-loading")).not.toBeInTheDocument()
    );
    expect(screen.getByTestId("chat-input")).not.toBeDisabled();
  });

  it("clears the input after sending", async () => {
    mockedApi.sendChatMessage.mockResolvedValue(assistantReply("ok"));
    render(<ChatPanel onTradeExecuted={jest.fn()} />);

    send("buy 5 AAPL");

    await waitFor(() => expect(screen.getByTestId("chat-input")).toHaveValue(""));
  });

  it("does not send an empty or whitespace-only message", () => {
    render(<ChatPanel onTradeExecuted={jest.fn()} />);

    fireEvent.change(screen.getByTestId("chat-input"), { target: { value: "   " } });
    fireEvent.click(screen.getByTestId("chat-send-button"));

    expect(mockedApi.sendChatMessage).not.toHaveBeenCalled();
  });

  it("shows executed trades inline as confirmations", async () => {
    mockedApi.sendChatMessage.mockResolvedValue(
      assistantReply("Bought it.", {
        trades: [
          {
            id: "t1",
            ticker: "AAPL",
            side: "buy",
            quantity: 5,
            price: 190.5,
            executed_at: new Date().toISOString(),
          },
        ],
      })
    );
    render(<ChatPanel onTradeExecuted={jest.fn()} />);

    send("buy 5 AAPL");

    const trade = await screen.findByTestId("chat-action-trade");
    expect(trade).toHaveTextContent("BUY");
    expect(trade).toHaveTextContent("AAPL");
    expect(trade).toHaveTextContent("190.50");
  });

  it("shows watchlist changes inline", async () => {
    mockedApi.sendChatMessage.mockResolvedValue(
      assistantReply("Added.", {
        watchlist_changes: [{ ticker: "PYPL", action: "add" }],
      })
    );
    render(<ChatPanel onTradeExecuted={jest.fn()} />);

    send("watch PYPL");

    expect(await screen.findByTestId("chat-action-watchlist")).toHaveTextContent("PYPL");
  });

  it("shows action errors returned with the reply", async () => {
    mockedApi.sendChatMessage.mockResolvedValue(
      assistantReply("I could not do that.", {
        errors: ["AAPL: Insufficient cash. Need $5000.00, have $100.00"],
      })
    );
    render(<ChatPanel onTradeExecuted={jest.fn()} />);

    send("buy 500 AAPL");

    expect(await screen.findByTestId("chat-action-error")).toHaveTextContent(
      "Insufficient cash"
    );
  });

  it("refreshes the portfolio after the assistant executes a trade", async () => {
    const onTradeExecuted = jest.fn();
    mockedApi.sendChatMessage.mockResolvedValue(
      assistantReply("Done.", {
        trades: [
          {
            id: "t1",
            ticker: "AAPL",
            side: "buy",
            quantity: 1,
            price: 190,
            executed_at: new Date().toISOString(),
          },
        ],
      })
    );
    render(<ChatPanel onTradeExecuted={onTradeExecuted} />);

    send("buy 1 AAPL");

    await waitFor(() => expect(onTradeExecuted).toHaveBeenCalled());
  });

  it("does not refresh when the reply carried no actions", async () => {
    const onTradeExecuted = jest.fn();
    mockedApi.sendChatMessage.mockResolvedValue(assistantReply("Just chatting."));
    render(<ChatPanel onTradeExecuted={onTradeExecuted} />);

    send("hello");

    await screen.findByTestId("chat-message-assistant");
    expect(onTradeExecuted).not.toHaveBeenCalled();
  });

  it("renders a request failure as an assistant message rather than crashing", async () => {
    mockedApi.sendChatMessage.mockRejectedValue(new Error("503: upstream unavailable"));
    render(<ChatPanel onTradeExecuted={jest.fn()} />);

    send("hello");

    expect(await screen.findByTestId("chat-message-assistant")).toHaveTextContent(
      "upstream unavailable"
    );
    expect(screen.queryByTestId("chat-loading")).not.toBeInTheDocument();
  });

  it("collapses and expands the panel", () => {
    render(<ChatPanel onTradeExecuted={jest.fn()} />);

    fireEvent.click(screen.getByTestId("chat-toggle"));
    expect(screen.queryByTestId("chat-input")).not.toBeInTheDocument();

    fireEvent.click(screen.getByTestId("chat-toggle"));
    expect(screen.getByTestId("chat-input")).toBeInTheDocument();
  });
});
