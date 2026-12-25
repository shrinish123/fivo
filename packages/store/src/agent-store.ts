import { create } from "zustand";
import {
  cancelAgentProposal,
  commitAgentProposal,
  deleteAgentFact,
  deleteAgentSession,
  renameAgentSession,
  listAgentFacts,
  listAgentMessages,
  listAgentSessions,
  streamAgentTurn,
  type AgentEvent,
  type AgentFact,
  type AgentMessageResponse,
  type AgentSessionResponse,
  type AgentToolResult,
  type AgentToolUse,
} from "@fivo/api";

// Combined view of a tool use + its result. The store collapses the
// two SSE events (`tool.start` then `tool.result`) into one step so the
// UI doesn't need to pair them up.
export interface ToolStep {
  toolId: string;
  name: string;
  argsPreview: Record<string, unknown>;
  stepSummary: string;
  status: "running" | "ok" | "error";
  resultSummary?: string;
  // Full tool-result payload (sans `ok`/`summary` — those are top-level
  // SSE fields). Used by ChartCard and other inline result renderers
  // without re-fetching. Optional because tools that just emit a status
  // line don't need data.
  resultData?: Record<string, unknown>;
}

export interface ProposalCard {
  proposalId: string;
  kind: string;
  payload: Record<string, unknown>;
  // Lifecycle. `proposed` is the default; flips on confirm/cancel
  // success. `committing`/`cancelling` are transient UI states.
  status:
    | "proposed"
    | "committing"
    | "committed"
    | "cancelling"
    | "cancelled"
    | "expired";
  error?: string;
}

export interface AgentError {
  code: string;
  message: string;
  retriable: boolean;
}

// One finalized turn (user → assistant). The shape mirrors how the
// backend persists rows — replay can hydrate this directly from
// listAgentMessages.
export interface AgentMessage {
  id: string;
  role: "user" | "assistant";
  content: string;
  toolSteps: ToolStep[];
  // Every draft made in the turn, in order ("add 200 for coffee and 500
  // for lunch" makes two).
  proposals: ProposalCard[];
  createdAt: string;
}

// In-flight turn — replaced wholesale when each SSE event arrives. The
// UI renders this alongside the finalized list and animates the
// typewriter on `text`.
interface CurrentTurn {
  // Which startTurn this is: events from an earlier stream are ignored.
  id: number;
  userText: string;
  messageId: string | null;
  text: string;
  toolSteps: ToolStep[];
  proposals: ProposalCard[];
  error: AgentError | null;
}

interface AgentState {
  sessionId: string | null;
  sessions: AgentSessionResponse[];
  messages: AgentMessage[];
  currentTurn: CurrentTurn | null;
  // What the agent keeps in mind in this chat (D4), oldest first.
  facts: AgentFact[];
  // The chat list (D5): the search it shows, and whether more pages exist.
  sessionsQuery: string;
  sessionsHasMore: boolean;

  newSession: () => void;
  // Forget everything (sign-out, or another user signing in).
  reset: () => void;
  loadSessions: (query?: string) => Promise<void>;
  loadMoreSessions: () => Promise<void>;
  renameSession: (id: string, title: string) => Promise<void>;
  deleteSession: (id: string) => Promise<void>;
  // force: the user picked this chat, so a turn in flight (or one that
  // failed) gives way. Without it a turn that started meanwhile wins.
  loadSession: (id: string, opts?: { force?: boolean }) => Promise<void>;
  startTurn: (text: string) => Promise<void>;
  confirmProposal: (
    proposalId: string,
    edits?: Record<string, unknown>,
  ) => Promise<void>;
  cancelProposal: (proposalId: string) => Promise<void>;
  forgetFact: (factId: string) => Promise<void>;
}



// The stream of the turn in flight, so a new turn, a new chat or a reset
// can stop it.
let activeStream: AbortController | null = null;

// Chats per page of the list, and how long after a new chat's first reply
// its written title is read.
const SESSIONS_PAGE = 30;
const TITLE_WAIT_MS = 4000;
// The newest list request and chat load: an older answer that lands
// later is dropped.
let sessionsRequest = 0;
let sessionLoad = 0;
// Bumped whenever the list is replaced (or the store reset): an older
// page asked for before that doesn't belong to the new list.
let listVersion = 0;
// The search the shown list was loaded with (the box may hold a newer one
// whose answer hasn't come, or failed): older pages follow this one.
let shownQuery = "";
// Renames and deletes made in this tab, laid over list answers: one read
// before the change landed (a refresh after a reply, an older page) can't
// show the old title or bring a deleted chat back. A rename's entry holds
// until a list request made after it was saved answers: that answer has
// the server's title, which may be a newer one from another tab.
let listAsk = 0;
const renamed = new Map<string, { title: string | null; savedAt: number | null }>();
const renaming = new Set<string>(); // one rename per chat at a time
const deleted = new Set<string>();
function withEdits(rows: AgentSessionResponse[], ask: number): AgentSessionResponse[] {
  return rows
    .filter((r) => !deleted.has(r.id))
    .map((r) => {
      const edit = renamed.get(r.id);
      if (!edit) return r;
      if (edit.savedAt !== null && ask > edit.savedAt) {
        renamed.delete(r.id);
        return r;
      }
      return { ...r, title: edit.title };
    });
}
let turnCounter = 0;
// Notes removed in this tab: filtered out of every notes answer, so one
// read before the delete landed (the reload after a reply) can't bring a
// removed note back. Ids are never reused.
const removedFacts = new Set<string>();
const withoutRemoved = (facts: AgentFact[]) => facts.filter((f) => !removedFacts.has(f.id));

function stopActiveStream(): void {
  activeStream?.abort();
  activeStream = null;
}

function emptyTurn(userText: string): CurrentTurn {
  turnCounter += 1;
  return {
    id: turnCounter,
    userText,
    messageId: null,
    text: "",
    toolSteps: [],
    proposals: [],
    error: null,
  };
}

function hydrateMessage(row: AgentMessageResponse): AgentMessage {
  const uses = row.tool_uses ?? [];
  const results = row.tool_results ?? [];
  const byId = new Map<string, AgentToolResult>(
    results.map((r) => [r.tool_use_id, r]),
  );
  const toolSteps: ToolStep[] = uses.map((u: AgentToolUse) => {
    const result = byId.get(u.tool_use_id);
    const resultData = result
      ? Object.fromEntries(
          Object.entries(result.result).filter(
            ([k]) => k !== "ok" && k !== "summary",
          ),
        )
      : undefined;
    return {
      toolId: u.tool_use_id,
      name: u.name,
      argsPreview: u.args,
      stepSummary: u.step_summary,
      status: result ? (result.ok ? "ok" : "error") : "running",
      resultSummary:
        (result?.result.summary as string | undefined) ??
        (result?.result.error as string | undefined),
      resultData,
    };
  });
  return {
    id: row.id,
    role: row.role,
    content: row.content,
    toolSteps,
    proposals: row.proposals.map((p) => ({
      proposalId: p.id,
      kind: p.kind,
      payload: p.payload,
      status: p.status,
    })),
    createdAt: row.created_at,
  };
}

export const useAgentStore = create<AgentState>((set, get) => ({
  sessionId: null,
  sessions: [],
  messages: [],
  currentTurn: null,
  facts: [],
  sessionsQuery: "",
  sessionsHasMore: false,

  newSession: () => {
    stopActiveStream();
    sessionLoad += 1; // a chat still loading doesn't open over the new one
    set({ sessionId: null, messages: [], currentTurn: null, facts: [] });
  },

  reset: () => {
    stopActiveStream();
    // Nothing still in flight lands in the next user's store.
    sessionLoad += 1;
    sessionsRequest += 1;
    listVersion += 1;
    shownQuery = "";
    renamed.clear();
    renaming.clear();
    deleted.clear();
    set({
      sessionId: null,
      sessions: [],
      messages: [],
      currentTurn: null,
      facts: [],
      sessionsQuery: "",
      sessionsHasMore: false,
    });
  },

  loadSessions: async (query) => {
    const q = (query ?? get().sessionsQuery).trim();
    const request = ++sessionsRequest;
    const ask = ++listAsk;
    set({ sessionsQuery: q });
    const page = await listAgentSessions({ q: q || undefined, limit: SESSIONS_PAGE });
    // A slower answer to an older request doesn't replace a newer one.
    if (request !== sessionsRequest) return;
    // The newest page replaces the list. (Older pages shown before go;
    // "Show older chats" brings them back.)
    listVersion += 1;
    shownQuery = q;
    set({ sessions: withEdits(page, ask), sessionsHasMore: page.length === SESSIONS_PAGE });
  },

  loadMoreSessions: async () => {
    const { sessions } = get();
    const last = sessions.at(-1);
    if (!last) return;
    const version = listVersion;
    const q = shownQuery;
    const ask = ++listAsk;
    const more = await listAgentSessions({
      q: q || undefined,
      before: last.updated_at,
      beforeId: last.id,
      limit: SESSIONS_PAGE,
    });
    // The list was replaced meanwhile (a refresh, a search, sign-out):
    // these rows follow a list that is gone.
    if (version !== listVersion) return;
    set((s) => ({
      sessions: [
        ...s.sessions,
        ...withEdits(more, ask).filter((m) => !s.sessions.some((x) => x.id === m.id)),
      ],
      sessionsHasMore: more.length === SESSIONS_PAGE,
    }));
  },

  renameSession: async (id, title) => {
    // A second rename while one is saving waits its turn in the form; the
    // title to put back on failure is then always one the server has.
    if (renaming.has(id)) throw new Error("A rename of this chat is still saving.");
    renaming.add(id);
    const before = get().sessions.find((x) => x.id === id);
    const earlier = renamed.get(id);
    const show = (t: string | null) =>
      set((s) => ({ sessions: s.sessions.map((x) => (x.id === id ? { ...x, title: t } : x)) }));
    renamed.set(id, { title, savedAt: null });
    show(title);
    try {
      const saved = await renameAgentSession(id, title);
      // The title as the server keeps it (spaces collapsed, cut to length).
      renamed.set(id, { title: saved.title, savedAt: listAsk });
      show(saved.title);
    } catch (err) {
      if (earlier) renamed.set(id, earlier);
      else renamed.delete(id);
      if (before) show(before.title);
      throw err;
    } finally {
      renaming.delete(id);
    }
  },

  deleteSession: async (id) => {
    await deleteAgentSession(id);
    deleted.add(id);
    set((s) => ({ sessions: s.sessions.filter((x) => x.id !== id) }));
    if (get().sessionId === id) get().newSession();
  },

  loadSession: async (id, opts) => {
    const turn = get().currentTurn;
    // Already open with a reply on its way: leave it be (Back to the page,
    // or the open chat picked again).
    if (id === get().sessionId && turn && !turn.error) return;
    const load = ++sessionLoad;
    if (opts?.force) {
      stopActiveStream();
      set({ currentTurn: null });
    }
    let res: Awaited<ReturnType<typeof listAgentMessages>>;
    let facts: AgentFact[];
    try {
      [res, facts] = await Promise.all([
        listAgentMessages(id),
        listAgentFacts(id).catch(() => [] as AgentFact[]),
      ]);
    } catch (err) {
      // Failed, but something newer has taken over (another chat picked,
      // New chat, a turn started): that one stands, so say nothing.
      if (load !== sessionLoad || get().currentTurn) return;
      throw err;
    }
    // The last chat picked wins over an earlier one that loaded slower.
    if (load !== sessionLoad) return;
    // A turn that started while this was loading (a voice note handed to
    // the agent) wins: don't replace it with the older conversation.
    if (get().currentTurn) return;
    set({
      sessionId: id,
      messages: res.messages.map(hydrateMessage),
      currentTurn: null,
      facts: withoutRemoved(facts),
    });
  },

  forgetFact: async (factId) => {
    const sessionId = get().sessionId;
    const removed = get().facts.find((f) => f.id === factId);
    removedFacts.add(factId);
    set((s) => ({ facts: s.facts.filter((f) => f.id !== factId) }));
    try {
      await deleteAgentFact(factId);
    } catch (err) {
      // Gone already (the agent forgot it): nothing to put back.
      if ((err as { status?: number }).status === 404) return;
      removedFacts.delete(factId);
      // Put back only this note, and only in the chat it was removed from.
      if (removed && get().sessionId === sessionId) {
        set((s) => ({
          facts: s.facts.some((f) => f.id === removed.id) ? s.facts : [...s.facts, removed],
        }));
      }
    }
  },

  confirmProposal: async (proposalId, edits) => {
    setProposalStatus(set, proposalId, { status: "committing" });
    try {
      const res = await commitAgentProposal(proposalId, edits);
      setProposalStatus(set, proposalId, {
        status: "committed",
      });
      // Surface the persisted resource summary as a result line on the
      // assistant message, so the user sees a confirmation crumb without
      // needing to navigate to /app/recurring etc.
      void res;
    } catch (err) {
      const message = err instanceof Error ? err.message : "Commit failed";
      setProposalStatus(set, proposalId, {
        status: "proposed",
        error: message,
      });
    }
  },

  cancelProposal: async (proposalId) => {
    setProposalStatus(set, proposalId, { status: "cancelling" });
    try {
      await cancelAgentProposal(proposalId);
      setProposalStatus(set, proposalId, { status: "cancelled" });
    } catch (err) {
      const message = err instanceof Error ? err.message : "Cancel failed";
      setProposalStatus(set, proposalId, {
        status: "proposed",
        error: message,
      });
    }
  },

  startTurn: async (text) => {
    const trimmed = text.trim();
    if (!trimmed) return;
    // A chat still loading (a ?chat= link) gives way to the turn, whether
    // that load later succeeds or fails.
    sessionLoad += 1;
    // Optimistic user message — assigned a temp id; the assistant
    // message_id arrives in the first SSE event.
    const userMsg: AgentMessage = {
      id: `local-${Date.now()}`,
      role: "user",
      content: trimmed,
      toolSteps: [],
      proposals: [],
      createdAt: new Date().toISOString(),
    };
    stopActiveStream();
    const turn = emptyTurn(trimmed);
    const stream = new AbortController();
    activeStream = stream;
    set((s) => ({
      messages: [...s.messages, userMsg],
      currentTurn: turn,
    }));

    const request = {
      session_id: get().sessionId,
      content: trimmed,
    };
    // Only this turn's own stream may touch it.
    const fail = (message: string) =>
      set((s) =>
        s.currentTurn?.id === turn.id && !s.currentTurn.error
          ? {
              currentTurn: {
                ...s.currentTurn,
                error: { code: "stream_error", message, retriable: true },
              },
            }
          : {},
      );

    try {
      await streamAgentTurn(request, {
        signal: stream.signal,
        onEvent: (event) => {
          if (get().currentTurn?.id === turn.id) handleEvent(set, get, event);
        },
        onError: fail,
      });
      // The stream ended with neither `done` nor `error` (a proxy or the
      // server closed it): say so, or the composer would stay locked.
      fail("The reply was cut off. Please try again.");
    } catch (err) {
      if (stream.signal.aborted) return;
      fail(err instanceof Error ? err.message : "Stream failed");
    } finally {
      if (activeStream === stream) activeStream = null;
    }
  },
}));

// Patches one proposal card, wherever it lives: on the in-flight
// `currentTurn` (it just streamed in) or on a finalized `messages[]`
// entry (after done). Keeps the confirm/cancel flow symmetric across the message
// lifecycle.
function setProposalStatus(
  set: (
    partial:
      | Partial<AgentState>
      | ((state: AgentState) => Partial<AgentState>),
  ) => void,
  proposalId: string,
  patch: Partial<Pick<ProposalCard, "status" | "error">>,
): void {
  const patched = (cards: ProposalCard[]): ProposalCard[] =>
    cards.some((c) => c.proposalId === proposalId)
      ? cards.map((c) => (c.proposalId === proposalId ? { ...c, ...patch } : c))
      : cards;
  set((s) => ({
    messages: s.messages.map((m) => {
      const next = patched(m.proposals);
      return next === m.proposals ? m : { ...m, proposals: next };
    }),
    currentTurn: s.currentTurn
      ? { ...s.currentTurn, proposals: patched(s.currentTurn.proposals) }
      : s.currentTurn,
  }));
}

function handleEvent(
  set: (
    partial:
      | Partial<AgentState>
      | ((state: AgentState) => Partial<AgentState>),
  ) => void,
  get: () => AgentState,
  event: AgentEvent,
): void {
  switch (event.type) {
    case "message.created":
      set((s) => ({
        sessionId: event.session_id,
        currentTurn: s.currentTurn
          ? { ...s.currentTurn, messageId: event.message_id }
          : s.currentTurn,
      }));
      return;

    case "text.delta":
      set((s) => ({
        currentTurn: s.currentTurn
          ? { ...s.currentTurn, text: s.currentTurn.text + event.delta }
          : s.currentTurn,
      }));
      return;

    case "tool.start":
      set((s) => {
        if (!s.currentTurn) return {};
        return {
          currentTurn: {
            ...s.currentTurn,
            toolSteps: [
              ...s.currentTurn.toolSteps,
              {
                toolId: event.tool_id,
                name: event.name,
                argsPreview: event.args_preview,
                stepSummary: event.step_summary,
                status: "running",
              },
            ],
          },
        };
      });
      return;

    case "tool.result":
      set((s) => {
        if (!s.currentTurn) return {};
        return {
          currentTurn: {
            ...s.currentTurn,
            toolSteps: s.currentTurn.toolSteps.map((step) =>
              step.toolId === event.tool_id
                ? {
                    ...step,
                    status: event.ok ? "ok" : "error",
                    resultSummary: event.summary,
                    resultData: event.data,
                  }
                : step,
            ),
          },
        };
      });
      return;

    case "card.proposal":
    case "workspace.update":
      // The same draft arrives under both events: add it once.
      set((s) => {
        const turn = s.currentTurn;
        if (!turn || turn.proposals.some((p) => p.proposalId === event.proposal_id)) {
          return {};
        }
        return {
          currentTurn: {
            ...turn,
            proposals: [
              ...turn.proposals,
              {
                proposalId: event.proposal_id,
                kind: event.kind,
                payload: event.payload,
                status: "proposed",
              },
            ],
          },
        };
      });
      return;

    case "error":
      set((s) => ({
        currentTurn: s.currentTurn
          ? {
              ...s.currentTurn,
              error: {
                code: event.code,
                message: event.message,
                retriable: event.retriable,
              },
            }
          : s.currentTurn,
      }));
      return;

    case "fact.kept": {
      const { type: _type, ...fact } = event;
      set((s) => ({ facts: [...s.facts.filter((f) => f.id !== fact.id), fact] }));
      return;
    }

    case "done": {
      const turn = get().currentTurn;
      if (!turn) return;
      // Read the notes again after every turn: the agent may have kept or
      // dropped one, and a new chat shows the user's notes for every chat
      // once it exists.
      const sessionId = get().sessionId;
      // The chat moves to the top of the list. A new one gets its written
      // title a moment after its first reply, so read the list once more.
      const isNew = !!sessionId && !get().sessions.some((x) => x.id === sessionId);
      const refresh = () => void get().loadSessions().catch(() => undefined);
      refresh();
      if (isNew) setTimeout(refresh, TITLE_WAIT_MS);
      if (sessionId) {
        void listAgentFacts(sessionId)
          .then((facts) => {
            if (get().sessionId === sessionId) set({ facts: withoutRemoved(facts) });
          })
          .catch(() => undefined);
      }
      const message: AgentMessage = {
        id: event.message_id,
        role: "assistant",
        content: turn.text,
        toolSteps: turn.toolSteps,
        proposals: turn.proposals,
        createdAt: new Date().toISOString(),
      };
      set((s) => ({
        messages: [...s.messages, message],
        currentTurn: null,
      }));
      return;
    }
  }
}
