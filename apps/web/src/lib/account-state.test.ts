import { describe, expect, it, vi } from "vitest";

vi.mock("@fivo/api", () => ({
  streamAgentTurn: vi.fn(),
  listAgentSessions: vi.fn(async () => []),
  listAgentMessages: vi.fn(),
  commitAgentProposal: vi.fn(),
  cancelAgentProposal: vi.fn(),
}));

import { useAgentStore, useSearchStore } from "@fivo/store";

import { clearAccountState, inDemoSession, markDemoSession } from "./account-state";

describe("clearAccountState", () => {
  it("leaves nothing of the last account's conversation behind", () => {
    useAgentStore.setState({
      sessionId: "00000000-0000-0000-0000-000000000001",
      sessions: [{ id: "s1", title: "Budget questions" }] as never,
      messages: [{ id: "m1", role: "user", content: "what do I owe?" }] as never,
    });

    clearAccountState();

    const { sessionId, sessions, messages, currentTurn } = useAgentStore.getState();
    expect({ sessionId, sessions, messages, currentTurn }).toEqual({
      sessionId: null,
      sessions: [],
      messages: [],
      currentTurn: null,
    });
  });

  it("clears the search box", () => {
    useSearchStore.setState({ query: "Swiggy" });

    clearAccountState();

    expect(useSearchStore.getState().query).toBe("");
  });

  it("ends the demo session", () => {
    expect(inDemoSession()).toBe(false);
    markDemoSession();
    expect(inDemoSession()).toBe(true);

    clearAccountState(); // signing in to a real account

    expect(inDemoSession()).toBe(false);
  });
});
