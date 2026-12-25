/**
 * Agent store reducer tests.
 *
 * The store lives in `@fivo/store/agent-store` but we host its unit tests
 * here because web already has vitest wired up. We exercise the reducer
 * by mocking `@fivo/api`'s `streamAgentTurn` to drive synthetic SSE events
 * through the store, then asserting the resulting state.
 */
import { act } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { AgentEvent, AgentStreamHandlers } from "@fivo/api";

vi.mock("@fivo/api", async () => {
  return {
    streamAgentTurn: vi.fn(),
    listAgentSessions: vi.fn(async () => []),
    listAgentMessages: vi.fn(),
    listAgentFacts: vi.fn(async () => []),
    deleteAgentFact: vi.fn(async () => undefined),
    commitAgentProposal: vi.fn(),
    cancelAgentProposal: vi.fn(),
  };
});

import {
  cancelAgentProposal,
  commitAgentProposal,
  listAgentFacts,
  listAgentMessages,
  streamAgentTurn,
} from "@fivo/api";
import { useAgentStore } from "@fivo/store";

const mockedStream = vi.mocked(streamAgentTurn);
const mockedList = vi.mocked(listAgentMessages);
const mockedCommit = vi.mocked(commitAgentProposal);
const mockedCancel = vi.mocked(cancelAgentProposal);

function driveStream(events: AgentEvent[]) {
  mockedStream.mockImplementationOnce(
    async (_req, handlers: AgentStreamHandlers) => {
      for (const e of events) handlers.onEvent(e);
    },
  );
}

beforeEach(() => {
  useAgentStore.setState({
    sessionId: null,
    sessions: [],
    messages: [],
    currentTurn: null,
  });
  mockedStream.mockReset();
  mockedList.mockReset();
  mockedCommit.mockReset();
  mockedCancel.mockReset();
});

afterEach(() => {
  vi.clearAllMocks();
});

describe("agent store reducer", () => {
  it("accumulates text.delta into currentTurn.text", async () => {
    driveStream([
      {
        type: "message.created",
        message_id: "00000000-0000-0000-0000-000000000aaa",
        session_id: "00000000-0000-0000-0000-000000000bbb",
      },
      { type: "text.delta", delta: "Hello " },
      { type: "text.delta", delta: "world." },
      { type: "done", message_id: "00000000-0000-0000-0000-000000000aaa" },
    ]);

    await act(async () => {
      await useAgentStore.getState().startTurn("hi there");
    });

    const state = useAgentStore.getState();
    expect(state.messages.map((m) => m.role)).toEqual(["user", "assistant"]);
    expect(state.messages[1].content).toBe("Hello world.");
    expect(state.currentTurn).toBeNull();
    expect(state.sessionId).toBe("00000000-0000-0000-0000-000000000bbb");
  });

  it("pairs tool.start + tool.result by tool_id", async () => {
    driveStream([
      {
        type: "message.created",
        message_id: "00000000-0000-0000-0000-000000000ccc",
        session_id: "00000000-0000-0000-0000-000000000ddd",
      },
      {
        type: "tool.start",
        tool_id: "t1",
        name: "list_transactions",
        args_preview: { limit: 5 },
        step_summary: "Looking at recent spends",
      },
      {
        type: "tool.result",
        tool_id: "t1",
        summary: "Found 5 transactions",
        ok: true,
      },
      { type: "text.delta", delta: "Here you go." },
      { type: "done", message_id: "00000000-0000-0000-0000-000000000ccc" },
    ]);

    await act(async () => {
      await useAgentStore.getState().startTurn("show last 5");
    });

    const assistant = useAgentStore.getState().messages[1];
    expect(assistant.toolSteps).toHaveLength(1);
    expect(assistant.toolSteps[0]).toMatchObject({
      toolId: "t1",
      name: "list_transactions",
      status: "ok",
      resultSummary: "Found 5 transactions",
    });
  });

  it("captures error events on currentTurn before done", async () => {
    driveStream([
      {
        type: "message.created",
        message_id: "00000000-0000-0000-0000-000000000eee",
        session_id: "00000000-0000-0000-0000-000000000fff",
      },
      {
        type: "error",
        code: "groq_error",
        message: "upstream 500",
        retriable: true,
      },
    ]);

    await act(async () => {
      await useAgentStore.getState().startTurn("hello");
    });

    const state = useAgentStore.getState();
    expect(state.currentTurn?.error).toMatchObject({
      code: "groq_error",
      message: "upstream 500",
      retriable: true,
    });
    // No `done` arrived — currentTurn stays non-null, no assistant
    // message gets appended.
    expect(state.messages.map((m) => m.role)).toEqual(["user"]);
  });

  it("flips proposal status on confirmProposal success", async () => {
    driveStream([
      {
        type: "message.created",
        message_id: "00000000-0000-0000-0000-000000000aaa",
        session_id: "00000000-0000-0000-0000-000000000bbb",
      },
      {
        type: "card.proposal",
        proposal_id: "00000000-0000-0000-0000-000000000ccc",
        kind: "recurring",
        payload: {
          merchant_name: "Netflix",
          amount: "199",
          frequency: "monthly",
        },
      },
      { type: "text.delta", delta: "Drafted." },
      { type: "done", message_id: "00000000-0000-0000-0000-000000000aaa" },
    ]);

    await act(async () => {
      await useAgentStore.getState().startTurn("netflix 199 monthly");
    });

    const assistantMsg = useAgentStore.getState().messages[1];
    expect(assistantMsg.proposals).toHaveLength(1);
    expect(assistantMsg.proposals[0].status).toBe("proposed");
    expect(assistantMsg.proposals[0].proposalId).toBe(
      "00000000-0000-0000-0000-000000000ccc",
    );

    mockedCommit.mockResolvedValueOnce({
      proposal: {
        id: "00000000-0000-0000-0000-000000000ccc",
        session_id: "00000000-0000-0000-0000-000000000bbb",
        message_id: "00000000-0000-0000-0000-000000000aaa",
        kind: "recurring",
        payload: {},
        status: "committed",
        result_id: "00000000-0000-0000-0000-000000000ddd",
        committed_at: "2026-06-14T12:00:00Z",
        expires_at: "2026-06-15T12:00:00Z",
        created_at: "2026-06-14T11:00:00Z",
      },
      resource: { id: "00000000-0000-0000-0000-000000000ddd" },
    });

    await act(async () => {
      await useAgentStore
        .getState()
        .confirmProposal("00000000-0000-0000-0000-000000000ccc", {
          amount: "229",
        });
    });

    expect(mockedCommit).toHaveBeenCalledWith(
      "00000000-0000-0000-0000-000000000ccc",
      { amount: "229" },
    );
    const updated = useAgentStore.getState().messages[1];
    expect(updated.proposals[0].status).toBe("committed");
  });

  it("keeps every draft of a turn, and a draft sent under both events once", async () => {
    const card = (id: string, merchant: string) => {
      const draft = {
        proposal_id: id,
        kind: "transaction" as const,
        payload: { merchant_name: merchant },
      };
      return [
        { type: "card.proposal" as const, ...draft },
        { type: "workspace.update" as const, ...draft },
      ];
    };
    driveStream([
      {
        type: "message.created",
        message_id: "00000000-0000-0000-0000-000000000aaa",
        session_id: "00000000-0000-0000-0000-000000000bbb",
      },
      ...card("00000000-0000-0000-0000-0000000000c1", "Chaayos"),
      ...card("00000000-0000-0000-0000-0000000000c2", "Social"),
      { type: "text.delta", delta: "Both drafts are ready." },
      { type: "done", message_id: "00000000-0000-0000-0000-000000000aaa" },
    ]);

    await act(async () => {
      await useAgentStore.getState().startTurn("chai 120 and dinner 450");
    });

    const cards = useAgentStore.getState().messages[1].proposals;
    expect(cards.map((c) => c.payload.merchant_name)).toEqual([
      "Chaayos",
      "Social",
    ]);

    mockedCancel.mockResolvedValueOnce({} as never);
    await act(async () => {
      await useAgentStore
        .getState()
        .cancelProposal("00000000-0000-0000-0000-0000000000c1");
    });
    expect(
      useAgentStore.getState().messages[1].proposals.map((c) => c.status),
    ).toEqual(["cancelled", "proposed"]);
  });

  it("flips proposal status on cancelProposal success", async () => {
    driveStream([
      {
        type: "message.created",
        message_id: "00000000-0000-0000-0000-000000000eee",
        session_id: "00000000-0000-0000-0000-000000000fff",
      },
      {
        type: "card.proposal",
        proposal_id: "00000000-0000-0000-0000-000000000111",
        kind: "recurring",
        payload: {},
      },
      { type: "done", message_id: "00000000-0000-0000-0000-000000000eee" },
    ]);
    await act(async () => {
      await useAgentStore.getState().startTurn("draft something");
    });

    mockedCancel.mockResolvedValueOnce({
      proposal: {
        id: "00000000-0000-0000-0000-000000000111",
        session_id: "00000000-0000-0000-0000-000000000fff",
        message_id: null,
        kind: "recurring",
        payload: {},
        status: "cancelled",
        result_id: null,
        committed_at: null,
        expires_at: "2026-06-15T12:00:00Z",
        created_at: "2026-06-14T11:00:00Z",
      },
    });

    await act(async () => {
      await useAgentStore
        .getState()
        .cancelProposal("00000000-0000-0000-0000-000000000111");
    });

    const msg = useAgentStore.getState().messages[1];
    expect(msg.proposals[0].status).toBe("cancelled");
    expect(mockedCancel).toHaveBeenCalledWith(
      "00000000-0000-0000-0000-000000000111",
    );
  });

  it("hydrates a session replay through loadSession", async () => {
    mockedList.mockResolvedValueOnce({
      session_id: "00000000-0000-0000-0000-000000000111",
      messages: [
        {
          id: "00000000-0000-0000-0000-000000000222",
          session_id: "00000000-0000-0000-0000-000000000111",
          role: "user",
          content: "what did I spend?",
          tool_uses: null,
          tool_results: null,
          proposals: [],
          created_at: "2026-06-14T10:00:00Z",
        },
        {
          id: "00000000-0000-0000-0000-000000000333",
          session_id: "00000000-0000-0000-0000-000000000111",
          role: "assistant",
          content: "You spent ₹1,200.",
          tool_uses: [
            {
              tool_use_id: "u1",
              name: "list_transactions",
              args: {},
              step_summary: "Reading spends",
            },
          ],
          tool_results: [
            {
              tool_use_id: "u1",
              result: { summary: "Found 3 transactions" },
              ok: true,
            },
          ],
          proposals: [
            {
              id: "00000000-0000-0000-0000-000000000444",
              kind: "transaction",
              payload: { merchant_name: "Subway" },
              status: "committed",
            },
          ],
          created_at: "2026-06-14T10:00:05Z",
        },
      ],
    });

    await act(async () => {
      await useAgentStore
        .getState()
        .loadSession("00000000-0000-0000-0000-000000000111");
    });

    const state = useAgentStore.getState();
    expect(state.sessionId).toBe("00000000-0000-0000-0000-000000000111");
    expect(state.messages).toHaveLength(2);
    expect(state.messages[1].toolSteps[0]).toMatchObject({
      toolId: "u1",
      name: "list_transactions",
      status: "ok",
      resultSummary: "Found 3 transactions",
    });
    // The turn's drafts come back with their state, so a reload shows
    // the cards again.
    expect(state.messages[1].proposals).toEqual([
      {
        proposalId: "00000000-0000-0000-0000-000000000444",
        kind: "transaction",
        payload: { merchant_name: "Subway" },
        status: "committed",
      },
    ]);
  });

  it("marks a turn whose stream ends without done or error as cut off", async () => {
    driveStream([{ type: "text.delta", delta: "Half a rep" }]);

    await act(async () => {
      await useAgentStore.getState().startTurn("hello");
    });

    const turn = useAgentStore.getState().currentTurn;
    expect(turn?.text).toBe("Half a rep");
    expect(turn?.error?.message).toMatch(/cut off/i);
  });

  it("ignores a stale stream once a new turn has started", async () => {
    let oldHandlers: AgentStreamHandlers | undefined;
    let releaseOld: () => void = () => {};
    mockedStream.mockImplementationOnce(async (_req, handlers) => {
      oldHandlers = handlers;
      await new Promise<void>((resolve) => {
        releaseOld = resolve;
      });
    });
    let first: Promise<void> = Promise.resolve();
    act(() => {
      first = useAgentStore.getState().startTurn("first question");
    });
    expect(oldHandlers?.signal?.aborted).toBe(false);

    // A voice note is handed to the agent while the first reply streams.
    driveStream([
      { type: "text.delta", delta: "Answer to the second." },
      { type: "done", message_id: "00000000-0000-0000-0000-000000000999" },
    ]);
    await act(async () => {
      useAgentStore.getState().newSession();
      await useAgentStore.getState().startTurn("second question");
    });
    expect(oldHandlers?.signal?.aborted).toBe(true);

    // The first stream's late events must not reach the new conversation.
    await act(async () => {
      oldHandlers?.onEvent({ type: "text.delta", delta: "stale text" });
      oldHandlers?.onEvent({
        type: "done",
        message_id: "00000000-0000-0000-0000-000000000888",
      });
      releaseOld();
      await first;
    });

    const state = useAgentStore.getState();
    expect(state.currentTurn).toBeNull();
    expect(state.messages.map((m) => m.content)).toEqual([
      "second question",
      "Answer to the second.",
    ]);
  });

  it("does not replace a turn that started while a session was loading", async () => {
    let release: (v: Awaited<ReturnType<typeof listAgentMessages>>) => void =
      () => {};
    mockedList.mockImplementationOnce(
      () =>
        new Promise((resolve) => {
          release = resolve;
        }),
    );
    let loading: Promise<void> = Promise.resolve();
    act(() => {
      loading = useAgentStore
        .getState()
        .loadSession("00000000-0000-0000-0000-000000000111");
    });

    driveStream([
      {
        type: "message.created",
        message_id: "00000000-0000-0000-0000-000000000aaa",
        session_id: "00000000-0000-0000-0000-000000000bbb",
      },
    ]);
    await act(async () => {
      await useAgentStore.getState().startTurn("from a voice note");
      release({
        session_id: "00000000-0000-0000-0000-000000000111",
        messages: [],
      });
      await loading;
    });

    const state = useAgentStore.getState();
    expect(state.sessionId).toBe("00000000-0000-0000-0000-000000000bbb");
    expect(state.messages.map((m) => m.content)).toEqual(["from a voice note"]);
  });

  it("reset forgets the conversation and the session list", async () => {
    driveStream([
      {
        type: "message.created",
        message_id: "00000000-0000-0000-0000-000000000aaa",
        session_id: "00000000-0000-0000-0000-000000000bbb",
      },
      { type: "text.delta", delta: "Hi." },
      { type: "done", message_id: "00000000-0000-0000-0000-000000000aaa" },
    ]);
    await act(async () => {
      await useAgentStore.getState().startTurn("hello");
    });
    useAgentStore.setState({
      sessions: [
        {
          id: "00000000-0000-0000-0000-000000000bbb",
          title: "hello",
          created_at: "2026-06-14T10:00:00Z",
          updated_at: "2026-06-14T10:00:00Z",
        },
      ],
    });

    act(() => useAgentStore.getState().reset());

    expect(useAgentStore.getState()).toMatchObject({
      sessionId: null,
      sessions: [],
      messages: [],
      currentTurn: null,
    });
  });

  it("does not bring back a note removed while the notes were reloading", async () => {
    const note = {
      id: "f1",
      kind: "plan",
      text: "gift fund 500",
      every_chat: false,
      created_at: "2026-12-26T10:00:00Z",
    };
    let answer: (facts: (typeof note)[]) => void = () => undefined;
    vi.mocked(listAgentFacts).mockImplementationOnce(
      () => new Promise((resolve) => (answer = resolve as typeof answer)),
    );
    driveStream([
      {
        type: "message.created",
        message_id: "00000000-0000-0000-0000-000000000aaa",
        session_id: "00000000-0000-0000-0000-000000000bbb",
      },
      { type: "text.delta", delta: "Noted." },
      { type: "done", message_id: "00000000-0000-0000-0000-000000000aaa" },
    ]);
    useAgentStore.setState({ facts: [note] as never });
    await act(async () => {
      await useAgentStore.getState().startTurn("keep 500 for a gift");
    });
    await act(async () => {
      await useAgentStore.getState().forgetFact("f1");
    });
    // The reload, read before the delete, answers now.
    await act(async () => {
      answer([note]);
      await Promise.resolve();
    });
    expect(useAgentStore.getState().facts).toEqual([]);
  });
});
