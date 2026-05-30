import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("@fivo/api", () => ({
  listChatSessions: vi.fn(),
  listChatMessages: vi.fn(),
  createChatSession: vi.fn(),
  postChatMessage: vi.fn(),
  streamAssistantReply: vi.fn(),
}));

vi.mock("@/components/voice-provider", () => ({
  useVoice: () => ({ openVoice: vi.fn() }),
}));

import {
  createChatSession,
  listChatMessages,
  listChatSessions,
  postChatMessage,
  streamAssistantReply,
} from "@fivo/api";
import AssistantPage from "./page";

const mockedListSessions = vi.mocked(listChatSessions);
const mockedListMessages = vi.mocked(listChatMessages);
const mockedCreateSession = vi.mocked(createChatSession);
const mockedPostMessage = vi.mocked(postChatMessage);
const mockedStream = vi.mocked(streamAssistantReply);

const SESSION_ID = "11111111-1111-1111-1111-111111111111";

describe("AssistantPage", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it("hydrates from the most recent session", async () => {
    mockedListSessions.mockResolvedValueOnce([
      {
        id: SESSION_ID,
        title: null,
        created_at: "2026-05-21T10:00:00Z",
        updated_at: "2026-05-21T10:00:00Z",
      },
    ]);
    mockedListMessages.mockResolvedValueOnce({
      session_id: SESSION_ID,
      messages: [
        {
          id: "m1",
          session_id: SESSION_ID,
          role: "user",
          content: "Hello",
          visualization_data: null,
          created_at: "2026-05-21T10:00:00Z",
        },
        {
          id: "m2",
          session_id: SESSION_ID,
          role: "assistant",
          content: "Hi there",
          visualization_data: null,
          created_at: "2026-05-21T10:00:01Z",
        },
      ],
    });

    render(<AssistantPage />);

    expect(await screen.findByText("Hello")).toBeInTheDocument();
    expect(await screen.findByText("Hi there")).toBeInTheDocument();
    expect(mockedListMessages).toHaveBeenCalledWith(SESSION_ID);
  });

  it("auto-creates a session and streams deltas on first submit", async () => {
    mockedListSessions.mockResolvedValueOnce([]);
    mockedCreateSession.mockResolvedValueOnce({
      id: SESSION_ID,
      title: null,
      created_at: "2026-05-21T10:00:00Z",
      updated_at: "2026-05-21T10:00:00Z",
    });
    mockedPostMessage.mockResolvedValueOnce({
      id: "m1",
      session_id: SESSION_ID,
      role: "user",
      content: "How much did I spend on coffee?",
    });
    mockedStream.mockImplementationOnce(async (_sid, handlers) => {
      handlers.onDelta("Roughly ");
      handlers.onDelta("$42 this month.");
      handlers.onDone("assistant-id");
    });

    render(<AssistantPage />);

    const input = await screen.findByTestId("assistant-input");
    fireEvent.change(input, {
      target: { value: "How much did I spend on coffee?" },
    });
    fireEvent.click(screen.getByTestId("assistant-send"));

    await waitFor(() => {
      expect(mockedCreateSession).toHaveBeenCalled();
      expect(mockedPostMessage).toHaveBeenCalledWith(
        SESSION_ID,
        "How much did I spend on coffee?",
      );
      expect(mockedStream).toHaveBeenCalled();
    });

    expect(
      await screen.findByText("Roughly $42 this month."),
    ).toBeInTheDocument();
    expect(
      screen.getByText("How much did I spend on coffee?"),
    ).toBeInTheDocument();
  });

  it("disables send when input is empty", async () => {
    mockedListSessions.mockResolvedValueOnce([]);
    render(<AssistantPage />);
    const send = await screen.findByTestId("assistant-send");
    expect(send).toBeDisabled();
  });
});
