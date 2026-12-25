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

import {
  listAgentMessages,
  listAgentSessions,
  renameAgentSession,
  streamAgentTurn,
} from "@fivo/api";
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
  useAgentStore.getState().reset(); // also forgets the renames and deletes laid over the list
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

  it("a list read before a delete doesn't bring the chat back", async () => {
    useAgentStore.setState({
      sessions: [chat(A, "2026-12-25T10:00:00Z"), chat(B, "2026-12-25T09:00:00Z")],
    });
    let finishOld: (v: ReturnType<typeof chat>[]) => void = () => undefined;
    mockedSessions.mockImplementationOnce(() => new Promise((r) => (finishOld = r)));
    const refresh = useAgentStore.getState().loadSessions("");
    await useAgentStore.getState().deleteSession(A);
    finishOld([chat(A, "2026-12-25T10:00:00Z"), chat(B, "2026-12-25T09:00:00Z")]);
    await refresh;
    expect(useAgentStore.getState().sessions.map((s) => s.id)).toEqual([B]);
  });

  it("a list read before a rename lands keeps the new title", async () => {
    useAgentStore.setState({ sessions: [chat(A, "2026-12-25T10:00:00Z")] });
    let finishOld: (v: ReturnType<typeof chat>[]) => void = () => undefined;
    mockedSessions.mockImplementationOnce(() => new Promise((r) => (finishOld = r)));
    let finishRename: (v: unknown) => void = () => undefined;
    vi.mocked(renameAgentSession).mockImplementationOnce(
      () => new Promise((r) => (finishRename = r)) as never,
    );
    const refresh = useAgentStore.getState().loadSessions("");
    const rename = useAgentStore.getState().renameSession(A, "Goa  trip");
    finishOld([chat(A, "2026-12-25T10:00:00Z")]); // read before the rename
    await refresh;
    expect(useAgentStore.getState().sessions[0].title).toBe("Goa  trip");
    finishRename({ ...chat(A, "2026-12-25T10:00:00Z"), title: "Goa trip" });
    await rename;
    expect(useAgentStore.getState().sessions[0].title).toBe("Goa trip");
  });

  it("a chat load that something newer took over fails silently", async () => {
    mockedMessages.mockRejectedValueOnce(new Error("gone"));
    const failing = useAgentStore.getState().loadSession(A, { force: true });
    useAgentStore.getState().newSession();
    await expect(failing).resolves.toBeUndefined();
  });

  it("a list asked for after a rename was saved shows the server's title", async () => {
    useAgentStore.setState({ sessions: [chat(A, "2026-12-25T10:00:00Z")] });
    vi.mocked(renameAgentSession).mockResolvedValueOnce({
      ...chat(A, "2026-12-25T10:00:00Z"),
      title: "Goa",
    });
    await useAgentStore.getState().renameSession(A, "Goa");
    // Another tab renamed it since.
    mockedSessions.mockResolvedValueOnce([{ ...chat(A, "2026-12-25T10:00:00Z"), title: "Beach" }]);
    await useAgentStore.getState().loadSessions("");
    expect(useAgentStore.getState().sessions[0].title).toBe("Beach");
  });

  it("refuses a second rename of a chat while one is saving", async () => {
    useAgentStore.setState({ sessions: [chat(A, "2026-12-25T10:00:00Z")] });
    vi.mocked(renameAgentSession).mockImplementationOnce(() => new Promise(() => undefined));
    void useAgentStore.getState().renameSession(A, "Goa");
    await expect(useAgentStore.getState().renameSession(A, "Beach")).rejects.toThrow();
  });

  it("a turn started while a linked chat loads wins even if that load fails", async () => {
    let fail: (e: Error) => void = () => undefined;
    mockedMessages.mockImplementationOnce(() => new Promise((_r, j) => (fail = j)));
    const loading = useAgentStore.getState().loadSession(A, { force: true });
    vi.mocked(streamAgentTurn).mockImplementationOnce(async () => undefined);
    await useAgentStore.getState().startTurn("hi");
    useAgentStore.setState({ currentTurn: null }); // the turn has finished
    fail(new Error("502"));
    await expect(loading).resolves.toBeUndefined();
  });

  it("a rename keeps the older pages shown", async () => {
    const rows = Array.from({ length: 35 }, (_, i) =>
      chat(`00000000-0000-0000-0000-0000000001${String(i).padStart(2, "0")}`, "2026-12-25T10:00:00Z"),
    );
    useAgentStore.setState({ sessions: rows });
    vi.mocked(renameAgentSession).mockResolvedValueOnce({ ...rows[33], title: "Old trip" });
    await useAgentStore.getState().renameSession(rows[33].id, "Old trip");
    const state = useAgentStore.getState();
    expect(state.sessions).toHaveLength(35);
    expect(state.sessions[33].title).toBe("Old trip");
    expect(mockedSessions).not.toHaveBeenCalled();
  });

  it("drops an older page asked for before the list was replaced", async () => {
    const page = Array.from({ length: 30 }, (_, i) =>
      chat(`00000000-0000-0000-0000-${String(100 + i).padStart(12, "0")}`, "2026-12-25T10:00:00Z"),
    );
    mockedSessions.mockResolvedValueOnce(page);
    await useAgentStore.getState().loadSessions("");
    let finishMore: (v: ReturnType<typeof chat>[]) => void = () => undefined;
    mockedSessions
      .mockImplementationOnce(() => new Promise((r) => (finishMore = r)))
      .mockResolvedValueOnce([chat(B, "2026-12-26T10:00:00Z")]);
    const more = useAgentStore.getState().loadMoreSessions();
    await useAgentStore.getState().loadSessions("");
    finishMore([chat(A, "2026-11-01T10:00:00Z")]);
    await more;
    expect(useAgentStore.getState().sessions.map((s) => s.id)).toEqual([B]);
  });

  it("pages with the search the shown list came from, not one that failed", async () => {
    const page = Array.from({ length: 30 }, (_, i) =>
      chat(`00000000-0000-0000-0000-${String(400 + i).padStart(12, "0")}`, "2026-12-25T10:00:00Z"),
    );
    mockedSessions.mockResolvedValueOnce(page);
    await useAgentStore.getState().loadSessions("");
    mockedSessions.mockRejectedValueOnce(new Error("offline"));
    await useAgentStore.getState().loadSessions("rent").catch(() => undefined);
    mockedSessions.mockResolvedValueOnce([chat(A, "2026-11-01T10:00:00Z")]);
    await useAgentStore.getState().loadMoreSessions();
    expect(mockedSessions).toHaveBeenLastCalledWith(
      expect.objectContaining({ q: undefined, beforeId: page[29].id }),
    );
  });

  it("drops an older page that lands after sign-out", async () => {
    const page = Array.from({ length: 30 }, (_, i) =>
      chat(`00000000-0000-0000-0000-${String(300 + i).padStart(12, "0")}`, "2026-12-25T10:00:00Z"),
    );
    mockedSessions.mockResolvedValueOnce(page);
    await useAgentStore.getState().loadSessions("");
    let finishMore: (v: ReturnType<typeof chat>[]) => void = () => undefined;
    mockedSessions.mockImplementationOnce(() => new Promise((r) => (finishMore = r)));
    const more = useAgentStore.getState().loadMoreSessions();
    useAgentStore.getState().reset();
    finishMore([chat(A, "2026-11-01T10:00:00Z")]);
    await more;
    expect(useAgentStore.getState().sessions).toEqual([]);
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
