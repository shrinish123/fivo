import { create } from "zustand";
import {
  cancelAgentProposal,
  commitAgentProposal,
  listAgentMessages,
  listAgentSessions,
  streamAgentTurn,
  type AgentEvent,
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

  newSession: () => void;
  loadSessions: () => Promise<void>;
  loadSession: (id: string) => Promise<void>;
  startTurn: (text: string) => Promise<void>;
  confirmProposal: (
    proposalId: string,
    edits?: Record<string, unknown>,
  ) => Promise<void>;
  cancelProposal: (proposalId: string) => Promise<void>;
}

function emptyTurn(userText: string): CurrentTurn {
  return {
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
    proposals: [],
    createdAt: row.created_at,
  };
}

export const useAgentStore = create<AgentState>((set, get) => ({
  sessionId: null,
  sessions: [],
  messages: [],
  currentTurn: null,

  newSession: () => set({ sessionId: null, messages: [], currentTurn: null }),

  loadSessions: async () => {
    const sessions = await listAgentSessions();
    set({ sessions });
  },

  loadSession: async (id) => {
    const res = await listAgentMessages(id);
    set({
      sessionId: id,
      messages: res.messages.map(hydrateMessage),
      currentTurn: null,
    });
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
    set((s) => ({
      messages: [...s.messages, userMsg],
      currentTurn: emptyTurn(trimmed),
    }));

    const request = {
      session_id: get().sessionId,
      content: trimmed,
    };

    try {
      await streamAgentTurn(request, {
        onEvent: (event) => handleEvent(set, get, event),
        onError: (message) =>
          set((s) => ({
            currentTurn: s.currentTurn
              ? {
                  ...s.currentTurn,
                  error: { code: "stream_error", message, retriable: true },
                }
              : s.currentTurn,
          })),
      });
    } catch (err) {
      const message = err instanceof Error ? err.message : "Stream failed";
      set((s) => ({
        currentTurn: s.currentTurn
          ? {
              ...s.currentTurn,
              error: { code: "stream_error", message, retriable: true },
            }
          : s.currentTurn,
      }));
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

    case "done": {
      const turn = get().currentTurn;
      if (!turn) return;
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
