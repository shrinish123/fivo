/**
 * The chat list in the agent store (D5): a chat picked from the list
 * opens even after a failed turn, the last pick wins, an older list
 * answer never replaces a newer one, and a refresh keeps older pages.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("@fivo/api", async () => ({
  streamAgentTurn: vi.fn(),
  listAgentSessions: vi.fn(async () => []),
  listAgentMessages: vi.fn(),
  listAgentFacts: vi.fn(async () => []),
  deleteAgentFact: vi.fn(async () => undefined),
  renameAgentSession: vi.fn(),
  deleteAgentSession: vi.fn(async () => undefined),
  commitAgentProposal: vi.fn(),
  cancelAgentProposal: vi.fn(),
}));

import { listAgentMessages, listAgentSessions } from "@fivo/api";
import { useAgentStore } from "@fivo/store";

const mockedMessages = vi.mocked(listAgentMessages);
const mockedSessions = vi.mocked(listAgentSessions);

const A = "00000000-0000-0000-0000-00000000000a";
const B = "00000000-0000-0000-0000-00000000000b";

function chat(id: string, updated_at: string) {
  return { id, title: id.slice(-1), created_at: updated_at, updated_at };
}

function replay(id: string) {
  return { session_id: id, messages: [] };
}

beforeEach(() => {
  useAgentStore.setState({
    sessionId: null,
    sessions: [],
    messages: [],
    currentTurn: null,
    facts: [],
    sessionsQuery: "",
    sessionsHasMore: false,
  });
});

afterEach(() => vi.clearAllMocks());

describe("chat list in the store", () => {
  it("opens a picked chat even when the last turn failed", async () => {
    useAgentStore.setState({
      currentTurn: {
        id: 1,
        userText: "hi",
        messageId: null,
        text: "",
        toolSteps: [],
        proposals: [],
        error: { code: "model_rate_limited", message: "busy", retriable: true },
      },
    });
    mockedMessages.mockResolvedValueOnce(replay(A));
    await useAgentStore.getState().loadSession(A, { force: true });
    expect(useAgentStore.getState().sessionId).toBe(A);
    expect(useAgentStore.getState().currentTurn).toBeNull();
  });

  it("keeps the chat picked last when an earlier pick loads slower", async () => {
    let finishA: (v: ReturnType<typeof replay>) => void = () => undefined;
    mockedMessages
      .mockImplementationOnce(() => new Promise((r) => (finishA = r)))
      .mockResolvedValueOnce(replay(B));
    const first = useAgentStore.getState().loadSession(A, { force: true });
    await useAgentStore.getState().loadSession(B, { force: true });
    finishA(replay(A));
    await first;
    expect(useAgentStore.getState().sessionId).toBe(B);
  });

  it("drops an older list answer that lands after a newer one", async () => {
    let finishOld: (v: ReturnType<typeof chat>[]) => void = () => undefined;
    mockedSessions
      .mockImplementationOnce(() => new Promise((r) => (finishOld = r)))
      .mockResolvedValueOnce([chat(B, "2026-12-25T10:00:00Z")]);
    const older = useAgentStore.getState().loadSessions("");
    await useAgentStore.getState().loadSessions("");
    finishOld([chat(A, "2026-12-25T09:00:00Z")]);
    await older;
    expect(useAgentStore.getState().sessions.map((s) => s.id)).toEqual([B]);
  });

  it("keeps older pages when the list refreshes after a turn", async () => {
    const page = Array.from({ length: 30 }, (_, i) =>
      chat(`00000000-0000-0000-0000-${String(100 + i).padStart(12, "0")}`, `2026-12-25T${String(23 - Math.floor(i / 2)).padStart(2, "0")}:${i % 2 ? "00" : "30"}:00Z`),
    );
    const older = chat(A, "2026-12-01T09:00:00Z");
    // The list as loaded: a first page, then an older page.
    mockedSessions.mockResolvedValueOnce(page);
    await useAgentStore.getState().loadSessions("");
    useAgentStore.setState({ sessions: [...page, older], sessionsHasMore: true });
    mockedSessions.mockResolvedValueOnce(page);
    await useAgentStore.getState().loadSessions(undefined, { keepOlder: true });
    const ids = useAgentStore.getState().sessions.map((s) => s.id);
    expect(ids.at(-1)).toBe(A);
    expect(ids).toHaveLength(31);
  });

  it("doesn't merge a refresh for another search into the list", async () => {
    const page = Array.from({ length: 30 }, (_, i) =>
      chat(`00000000-0000-0000-0000-${String(200 + i).padStart(12, "0")}`, "2026-12-25T10:00:00Z"),
    );
    mockedSessions.mockResolvedValueOnce([chat(A, "2026-12-01T09:00:00Z")]);
    await useAgentStore.getState().loadSessions("");
    useAgentStore.setState({ sessionsQuery: "rent" });
    mockedSessions.mockResolvedValueOnce(page);
    await useAgentStore.getState().loadSessions(undefined, { keepOlder: true });
    expect(useAgentStore.getState().sessions.map((s) => s.id)).not.toContain(A);
  });

  it("a new chat wins over a chat still loading", async () => {
    let finish: (v: ReturnType<typeof replay>) => void = () => undefined;
    mockedMessages.mockImplementationOnce(() => new Promise((r) => (finish = r)));
    const pick = useAgentStore.getState().loadSession(B, { force: true });
    useAgentStore.getState().newSession();
    finish(replay(B));
    await pick;
    expect(useAgentStore.getState().sessionId).toBeNull();
  });

  it("re-opening the chat with a reply on its way leaves the reply alone", async () => {
    const turn = {
      id: 2,
      userText: "hi",
      messageId: null,
      text: "Working on",
      toolSteps: [],
      proposals: [],
      error: null,
    };
    useAgentStore.setState({ sessionId: A, currentTurn: turn });
    await useAgentStore.getState().loadSession(A, { force: true });
    expect(useAgentStore.getState().currentTurn).toEqual(turn);
    expect(mockedMessages).not.toHaveBeenCalled();
  });

  it("forgets the search on sign-out", () => {
    useAgentStore.setState({ sessionsQuery: "swiggy", sessionsHasMore: true });
    useAgentStore.getState().reset();
    expect(useAgentStore.getState().sessionsQuery).toBe("");
    expect(useAgentStore.getState().sessionsHasMore).toBe(false);
  });
});
