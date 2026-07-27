"use client";

import {
  downloadMonthlySummaryPdf,
  downloadTransactionsCsv,
  listRecentAgentActions,
  type AgentRecentAction,
} from "@fivo/api";
import {
  useAgentStore,
  type AgentMessage,
  type ProposalCard,
  type ToolStep,
} from "@fivo/store";
import { AuditConfirm } from "@/components/agent/audit-confirm";
import { BudgetConfirm } from "@/components/agent/budget-confirm";
import { ChartCard } from "@/components/agent/chart-card";
import { DistributeConfirm } from "@/components/agent/distribute-confirm";
import { RecurringConfirm } from "@/components/agent/recurring-confirm";
import { TransactionConfirm } from "@/components/agent/transaction-confirm";
import { Workspace } from "@/components/agent/workspace";
import { useUser } from "@/components/user-provider";
import { useCallback, useEffect, useRef, useState } from "react";

// P1 view of the agent. Single column (no Workspace yet — that lands in P5
// alongside the distribute proposal flow). Hub greeting renders when
// messages.length === 0; otherwise a ChatList + Composer.

export default function AgentPage() {
  const sessionId = useAgentStore((s) => s.sessionId);
  const messages = useAgentStore((s) => s.messages);
  const currentTurn = useAgentStore((s) => s.currentTurn);
  const newSession = useAgentStore((s) => s.newSession);
  const startTurn = useAgentStore((s) => s.startTurn);
  const loadSessions = useAgentStore((s) => s.loadSessions);

  const [input, setInput] = useState("");
  const [sending, setSending] = useState(false);
  const scrollRef = useRef<HTMLDivElement | null>(null);

  // Load any prior agent sessions for the history dropdown (P8 will wire
  // the dropdown UI; for now we just preload so the list isn't empty later).
  useEffect(() => {
    loadSessions().catch(() => {});
    // Reset to a fresh session on mount — agent UX is "start where you
    // left off only if explicitly resumed", per the design.
    newSession();
  }, [loadSessions, newSession]);

  // Auto-scroll on new messages / streaming deltas.
  useEffect(() => {
    const el = scrollRef.current;
    if (el && typeof el.scrollTo === "function") {
      el.scrollTo({ top: el.scrollHeight, behavior: "smooth" });
    }
  }, [messages.length, currentTurn?.text, currentTurn?.toolSteps.length]);

  const handleSubmit = useCallback(
    async (raw: string) => {
      const content = raw.trim();
      if (!content || sending) return;
      setSending(true);
      try {
        await startTurn(content);
      } finally {
        setSending(false);
        setInput("");
      }
    },
    [sending, startTurn],
  );

  const empty = messages.length === 0 && !currentTurn;

  return (
    <div
      className="mx-auto max-w-7xl grid xl:grid-cols-[minmax(0,3fr)_minmax(0,2fr)] gap-6"
      style={{ minHeight: "calc(100vh - 8rem)" }}
    >
      <div className="flex flex-col min-w-0">
        <AgentHeader hasSession={!!sessionId} onNew={newSession} />

        <div ref={scrollRef} className="flex-1 overflow-y-auto pr-2">
          {empty ? (
            <EmptyHub onSuggest={handleSubmit} />
          ) : (
            <ChatList messages={messages} currentTurn={currentTurn} />
          )}
        </div>

        <Composer
          value={input}
          onChange={setInput}
          onSubmit={() => handleSubmit(input)}
          disabled={sending}
        />
      </div>
      <div className="hidden xl:block sticky top-24 self-start max-h-[calc(100vh-8rem)]">
        <Workspace />
      </div>
    </div>
  );
}

// ------------------------------------------------------------------ header

function AgentHeader({
  hasSession,
  onNew,
}: {
  hasSession: boolean;
  onNew: () => void;
}) {
  const sessions = useAgentStore((s) => s.sessions);
  const loadSession = useAgentStore((s) => s.loadSession);
  const [historyOpen, setHistoryOpen] = useState(false);
  return (
    <header className="flex items-center justify-between py-5 relative">
      <div className="flex items-center gap-3">
        <span
          className="material-symbols-outlined text-3xl text-on-surface"
          aria-hidden
        >
          auto_awesome
        </span>
        <div>
          <h1 className="text-headline-small font-medium">Fivo Agent</h1>
          <p className="text-body-small text-on-surface-variant">
            Ready · acts with your approval
          </p>
        </div>
      </div>
      <div className="flex items-center gap-1">
        <button
          type="button"
          onClick={() => setHistoryOpen((v) => !v)}
          disabled={sessions.length === 0}
          aria-label="Past sessions"
          aria-expanded={historyOpen}
          className="size-9 grid place-items-center rounded-full text-on-surface-variant hover:bg-surface-container disabled:opacity-40"
        >
          <span className="material-symbols-outlined text-xl" aria-hidden>
            history
          </span>
        </button>
        <button
          type="button"
          onClick={onNew}
          disabled={!hasSession}
          className="text-label-small text-on-surface-variant hover:text-on-surface disabled:opacity-40 px-2"
        >
          + New chat
        </button>
        {historyOpen ? (
          <div
            role="menu"
            className="absolute right-0 top-16 w-72 max-h-80 overflow-y-auto rounded-2xl border border-outline-variant bg-surface-container shadow-lg z-10"
          >
            {sessions.length === 0 ? (
              <p className="text-body-small text-on-surface-variant px-4 py-3">
                No past chats yet.
              </p>
            ) : (
              <ul className="divide-y divide-outline-variant/40">
                {sessions.map((s) => (
                  <li key={s.id}>
                    <button
                      type="button"
                      role="menuitem"
                      onClick={() => {
                        setHistoryOpen(false);
                        void loadSession(s.id);
                      }}
                      className="w-full text-left px-4 py-2 hover:bg-surface-container-high"
                    >
                      <p className="text-body-small text-on-surface truncate">
                        {s.title || "Untitled chat"}
                      </p>
                      <p className="text-label-small text-on-surface-variant">
                        {new Date(s.updated_at).toLocaleDateString(undefined, {
                          month: "short",
                          day: "numeric",
                        })}
                      </p>
                    </button>
                  </li>
                ))}
              </ul>
            )}
          </div>
        ) : null}
      </div>
    </header>
  );
}

// -------------------------------------------------------------------- hub

const HUB_CHIPS = [
  "Show my last 5 transactions",
  "What did I spend at Starbucks this month?",
  "How much did I spend on food last month?",
  "Summarise my income for May",
];

function EmptyHub({ onSuggest }: { onSuggest: (text: string) => void }) {
  const { user } = useUser();
  const greeting = `Hi ${user?.first_name ?? "there"} — what should I take care of?`;
  return (
    <div className="flex flex-col items-center text-center py-10 gap-6">
      <h2 className="text-headline-medium font-medium max-w-md">{greeting}</h2>
      <p className="text-body-medium text-on-surface-variant max-w-md">
        Tell me in plain words. I&apos;ll do the work, show you the plan, and
        ask before anything changes.
      </p>
      <div className="grid grid-cols-2 gap-3 w-full max-w-lg pt-2">
        {HUB_CHIPS.map((chip) => (
          <button
            key={chip}
            type="button"
            onClick={() => onSuggest(chip)}
            className="text-body-small text-left px-4 py-3 rounded-2xl bg-surface-container border border-outline-variant hover:bg-surface-container-high"
          >
            {chip}
          </button>
        ))}
      </div>
      <RecentActionsList />
    </div>
  );
}

// Last 5 committed proposals — closes the loop on "what did I do here
// recently". Each entry has a per-kind summary; clicking a row could
// later deep-link into the corresponding session (P8 follow-up).
function RecentActionsList() {
  const [actions, setActions] = useState<AgentRecentAction[]>([]);
  useEffect(() => {
    listRecentAgentActions()
      .then(setActions)
      .catch(() => {});
  }, []);
  if (actions.length === 0) return null;
  return (
    <section className="w-full max-w-lg text-left">
      <SectionLabel label="Recent actions" />
      <ul className="rounded-2xl border border-outline-variant bg-surface-container divide-y divide-outline-variant/40">
        {actions.map((a) => (
          <li key={a.id} className="px-4 py-2 flex items-center justify-between">
            <span className="text-body-small text-on-surface truncate">
              {summarizeAction(a)}
            </span>
            <span className="text-label-small text-on-surface-variant">
              {a.committed_at
                ? new Date(a.committed_at).toLocaleDateString(undefined, {
                    month: "short",
                    day: "numeric",
                  })
                : ""}
            </span>
          </li>
        ))}
      </ul>
    </section>
  );
}

function summarizeAction(a: AgentRecentAction): string {
  const p = a.payload as Record<string, unknown>;
  const op = p.op as string | undefined;
  if (a.kind === "recurring") {
    const verb = op === "update" ? "Updated" : "Saved";
    return `${verb} recurring · ${p.merchant_name ?? "rule"}`;
  }
  if (a.kind === "distribute") {
    if (op === "clear") {
      return `Undid distribution · ${p.merchant_name ?? "purchase"}`;
    }
    return `Distributed · ${p.merchant_name ?? "purchase"} over ${
      p.months ?? "?"
    } months`;
  }
  if (a.kind === "audit") {
    const ids = (p.recurring_ids as string[]) ?? [];
    return `${p.action === "cancel" ? "Cancelled" : "Paused"} ${ids.length} rule${ids.length === 1 ? "" : "s"}`;
  }
  if (a.kind === "transaction") {
    const verb =
      op === "update" ? "Edited" : op === "delete" ? "Deleted" : "Added";
    return `${verb} · ${p.merchant_name ?? "transaction"}`;
  }
  if (a.kind === "budget") {
    return `Budget set · ${p.category_name ?? "category"}`;
  }
  return `${a.kind} action`;
}

function SectionLabel({ label }: { label: string }) {
  return (
    <h3 className="text-label-small text-on-surface-variant uppercase tracking-wide mb-1.5 mt-1">
      {label}
    </h3>
  );
}

// -------------------------------------------------------------- chat list

function ChatList({
  messages,
  currentTurn,
}: {
  messages: AgentMessage[];
  currentTurn: ReturnType<typeof useAgentStore.getState>["currentTurn"];
}) {
  return (
    <div className="flex flex-col gap-5 py-6">
      {messages.map((m) => (
        <MessageRow key={m.id} message={m} />
      ))}
      {currentTurn ? <InflightTurn turn={currentTurn} /> : null}
    </div>
  );
}

function MessageRow({ message }: { message: AgentMessage }) {
  if (message.role === "user") {
    return (
      <div className="self-end max-w-[80%] bg-primary text-on-primary px-4 py-2.5 rounded-2xl rounded-br-md">
        <p className="text-body-medium whitespace-pre-wrap">{message.content}</p>
      </div>
    );
  }
  return (
    <div className="self-start max-w-[90%] flex gap-3">
      <AgentAvatar />
      <div className="flex flex-col gap-2 min-w-0">
        {message.toolSteps.length > 0 ? (
          <ThinkingTrace steps={message.toolSteps} />
        ) : null}
        <ChartSteps steps={message.toolSteps} />
        <ExportSteps steps={message.toolSteps} />
        {message.proposal ? <ProposalCardView proposal={message.proposal} /> : null}
        {message.content ? (
          <p className="text-body-medium whitespace-pre-wrap text-on-surface">
            {message.content}
          </p>
        ) : null}
      </div>
    </div>
  );
}

function InflightTurn({
  turn,
}: {
  turn: NonNullable<ReturnType<typeof useAgentStore.getState>["currentTurn"]>;
}) {
  return (
    <div className="self-start max-w-[90%] flex gap-3">
      <AgentAvatar />
      <div className="flex flex-col gap-2 min-w-0">
        {turn.toolSteps.length > 0 ? (
          <ThinkingTrace steps={turn.toolSteps} active />
        ) : null}
        <ChartSteps steps={turn.toolSteps} />
        <ExportSteps steps={turn.toolSteps} />
        {turn.proposal ? <ProposalCardView proposal={turn.proposal} /> : null}
        {turn.text ? (
          <p className="text-body-medium whitespace-pre-wrap text-on-surface">
            {turn.text}
            <span className="inline-block w-2 h-4 bg-on-surface ml-1 animate-pulse align-text-bottom" />
          </p>
        ) : turn.toolSteps.length === 0 ? (
          <p className="text-body-small text-on-surface-variant italic">
            Thinking…
          </p>
        ) : null}
        {turn.error ? (
          <p className="text-body-small text-error">
            {friendlyErrorMessage(turn.error.code)}
          </p>
        ) : null}
      </div>
    </div>
  );
}

// Renders a <ChartCard> for every chart-producing tool step that has
// landed result data. The agent itself doesn't decide to "show a chart"
// — the UI just renders one for tools whose results are chart-shaped.
const CHART_TOOLS = new Set(["category_breakdown", "spending_trend"]);

function ChartSteps({ steps }: { steps: ToolStep[] }) {
  const chartSteps = steps.filter(
    (s) => CHART_TOOLS.has(s.name) && s.status === "ok" && s.resultData,
  );
  if (chartSteps.length === 0) return null;
  return (
    <div className="flex flex-col gap-3">
      {chartSteps.map((step) => (
        <ChartCard
          key={step.toolId}
          toolName={step.name}
          data={step.resultData ?? {}}
        />
      ))}
    </div>
  );
}

// Routes the proposal to the right confirmation card by `kind`. Each card
// then switches internally on payload.op — a "transaction" proposal can be
// a create, an edit, or a delete.
function ProposalCardView({ proposal }: { proposal: ProposalCard }) {
  if (proposal.kind === "recurring") {
    return <RecurringConfirm proposal={proposal} />;
  }
  if (proposal.kind === "distribute") {
    return <DistributeConfirm proposal={proposal} />;
  }
  if (proposal.kind === "audit") {
    return <AuditConfirm proposal={proposal} />;
  }
  if (proposal.kind === "transaction") {
    return <TransactionConfirm proposal={proposal} />;
  }
  if (proposal.kind === "budget") {
    return <BudgetConfirm proposal={proposal} />;
  }
  return (
    <div className="px-4 py-3 rounded-xl border border-outline-variant bg-surface-container text-on-surface-variant text-body-small">
      Card for <code>{proposal.kind}</code> is not yet implemented.
    </div>
  );
}

// The prepare_export tool returns an endpoint descriptor, not bytes — the
// download happens here, through the authed API client, so the file never
// has to travel through the SSE stream.
function ExportSteps({ steps }: { steps: ToolStep[] }) {
  const exportSteps = steps.filter(
    (s) => s.name === "prepare_export" && s.status === "ok" && s.resultData,
  );
  if (exportSteps.length === 0) return null;
  return (
    <div className="flex flex-col gap-2">
      {exportSteps.map((step) => (
        <ExportChip
          key={step.toolId}
          descriptor={
            (step.resultData?.export ?? {}) as {
              format?: string;
              params?: Record<string, string>;
              label?: string;
            }
          }
        />
      ))}
    </div>
  );
}

function ExportChip({
  descriptor,
}: {
  descriptor: {
    format?: string;
    params?: Record<string, string>;
    label?: string;
  };
}) {
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState(false);
  if (!descriptor.format) return null;

  const onDownload = async () => {
    setBusy(true);
    setFailed(false);
    try {
      if (descriptor.format === "csv") {
        await downloadTransactionsCsv(descriptor.params ?? {});
      } else {
        await downloadMonthlySummaryPdf(descriptor.params?.month);
      }
    } catch {
      setFailed(true);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="flex flex-col gap-1">
      <button
        type="button"
        onClick={() => void onDownload()}
        disabled={busy}
        className="self-start flex items-center gap-2 px-4 py-2 rounded-full border border-outline-variant bg-surface-container hover:bg-surface-container-high disabled:opacity-40"
      >
        <span className="material-symbols-outlined text-base text-primary" aria-hidden>
          {busy ? "progress_activity" : "download"}
        </span>
        <span className="text-body-small text-on-surface">
          {descriptor.label ?? `Download ${descriptor.format.toUpperCase()}`}
        </span>
      </button>
      {failed ? (
        <p className="text-label-small text-error">
          Download failed. Please try again.
        </p>
      ) : null}
    </div>
  );
}

// Map backend error codes to user-friendly messages. NEVER display the
// raw `event.message` — the backend sometimes embeds upstream provider
// response bodies (Groq org ids, billing URLs, rate-limit internals) in
// log-grade strings that should never reach end users.
function friendlyErrorMessage(code: string): string {
  switch (code) {
    case "groq_quota_daily":
      return "The agent is at its daily limit. Please try again later.";
    case "agent_unavailable":
      return "The agent had trouble responding. Please try again.";
    case "stream_error":
      return "Lost connection while the agent was replying. Please try again.";
    case "user_missing":
      return "Your session has expired. Please sign in again.";
    case "internal":
    default:
      return "Something went wrong. Please try again.";
  }
}

function AgentAvatar() {
  return (
    <div className="w-8 h-8 shrink-0 rounded-full bg-primary-container flex items-center justify-center">
      <span
        className="material-symbols-outlined text-base text-on-primary-container"
        aria-hidden
      >
        auto_awesome
      </span>
    </div>
  );
}

// --------------------------------------------------------- thinking trace

function ThinkingTrace({
  steps,
  active = false,
}: {
  steps: ToolStep[];
  active?: boolean;
}) {
  const [expanded, setExpanded] = useState(active);
  const okCount = steps.filter((s) => s.status === "ok").length;
  const label = active
    ? `Working · ${steps.length} step${steps.length === 1 ? "" : "s"}`
    : `Worked through ${okCount}/${steps.length} step${steps.length === 1 ? "" : "s"}`;
  return (
    <div className="rounded-xl bg-surface-container-low/60 overflow-hidden">
      <button
        type="button"
        onClick={() => setExpanded((v) => !v)}
        className="w-full flex items-center justify-between px-3 py-1.5 text-label-small text-on-surface-variant hover:bg-surface-container"
      >
        <span>{label}</span>
        <span className="material-symbols-outlined text-base opacity-60">
          {expanded ? "expand_less" : "expand_more"}
        </span>
      </button>
      {expanded ? (
        <ul className="divide-y divide-outline-variant/30">
          {steps.map((step) => (
            <li key={step.toolId}>
              <ToolCard step={step} />
            </li>
          ))}
        </ul>
      ) : null}
    </div>
  );
}

// Per-step inline card. Used inside <ThinkingTrace> for P2; reused in
// <ChartCard> (P4) and <Workspace> mirror (P5).
function ToolCard({ step }: { step: ToolStep }) {
  return (
    <div className="flex items-center gap-2.5 px-3 py-1.5">
      <StepIcon status={step.status} />
      <div className="flex-1 min-w-0">
        <p className="text-body-small text-on-surface truncate">
          {step.stepSummary || step.name}
        </p>
        {step.resultSummary ? (
          <p className="text-label-small text-on-surface-variant truncate">
            {step.resultSummary}
          </p>
        ) : null}
      </div>
    </div>
  );
}

function StepIcon({ status }: { status: ToolStep["status"] }) {
  if (status === "running") {
    return (
      <span
        className="material-symbols-outlined text-base text-primary animate-spin"
        aria-hidden
      >
        progress_activity
      </span>
    );
  }
  if (status === "ok") {
    return (
      <span
        className="material-symbols-outlined text-base text-tertiary"
        aria-hidden
      >
        check_circle
      </span>
    );
  }
  return (
    <span
      className="material-symbols-outlined text-base text-error"
      aria-hidden
    >
      error
    </span>
  );
}

// ---------------------------------------------------------------- composer

function Composer({
  value,
  onChange,
  onSubmit,
  disabled,
}: {
  value: string;
  onChange: (v: string) => void;
  onSubmit: () => void;
  disabled: boolean;
}) {
  const canSend = !disabled && value.trim().length > 0;
  return (
    <form
      onSubmit={(e) => {
        e.preventDefault();
        onSubmit();
      }}
      className="sticky bottom-0 bg-surface-container-lowest pt-6 pb-4"
    >
      <div
        className={
          "flex gap-3 items-end rounded-3xl border bg-surface-container px-5 py-3 " +
          "transition-colors focus-within:border-primary/60 " +
          "border-outline-variant/60"
        }
      >
        <textarea
          value={value}
          onChange={(e) => onChange(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter" && !e.shiftKey) {
              e.preventDefault();
              onSubmit();
            }
          }}
          placeholder="Ask me anything about your money…"
          rows={1}
          disabled={disabled}
          className={
            "flex-1 bg-transparent resize-none outline-none " +
            "text-body-large placeholder:text-on-surface-variant/70 " +
            "py-1.5 leading-relaxed max-h-48 min-h-[1.75rem]"
          }
        />
        <button
          type="submit"
          disabled={!canSend}
          className={
            "shrink-0 size-10 rounded-full flex items-center justify-center " +
            "transition-all " +
            (canSend
              ? "bg-primary text-on-primary hover:opacity-90"
              : "bg-surface-container-high text-on-surface-variant/60")
          }
          aria-label="Send"
        >
          <span className="material-symbols-outlined text-xl" aria-hidden>
            arrow_upward
          </span>
        </button>
      </div>
      <p className="mt-2 text-label-small text-on-surface-variant/60 text-center">
        Press <kbd className="font-mono">Enter</kbd> to send ·{" "}
        <kbd className="font-mono">Shift+Enter</kbd> for a new line
      </p>
    </form>
  );
}
