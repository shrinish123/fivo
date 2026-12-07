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
import { BrandMark } from "@/components/brand-mark";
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
    // Full-bleed two-pane layout: cancel the shell's main padding so the
    // chat fills the viewport under the top bar, with the composer docked
    // to the bottom edge and the workspace as a full-height right rail.
    <div className="-mx-4 -my-5 flex h-[calc(100vh-3.5rem)] min-h-0 md:-mx-8 md:-my-6">
      <section className="flex min-w-0 flex-1 flex-col">
        <AgentHeader hasSession={!!sessionId} onNew={newSession} busy={sending} />

        <div ref={scrollRef} className="flex min-h-0 flex-1 flex-col overflow-y-auto">
          <div className="mx-auto flex w-full max-w-3xl flex-1 flex-col px-6">
            {empty ? (
              <EmptyHub onSuggest={handleSubmit} />
            ) : (
              <ChatList messages={messages} currentTurn={currentTurn} />
            )}
          </div>
        </div>

        <div className="shrink-0 bg-background">
          <div className="mx-auto w-full max-w-3xl px-6 pb-4 pt-2">
            <Composer
              value={input}
              onChange={setInput}
              onSubmit={() => handleSubmit(input)}
              disabled={sending}
            />
          </div>
        </div>
      </section>

      <aside className="hidden w-[380px] shrink-0 flex-col overflow-y-auto border-l border-outline-variant bg-surface-container-low xl:flex [&>aside]:min-h-full [&>aside]:rounded-none [&>aside]:border-0 [&>aside]:bg-transparent">
        <Workspace />
      </aside>
    </div>
  );
}

// ------------------------------------------------------------------ header

function AgentHeader({
  hasSession,
  onNew,
  busy,
}: {
  hasSession: boolean;
  onNew: () => void;
  busy: boolean;
}) {
  const sessions = useAgentStore((s) => s.sessions);
  const loadSession = useAgentStore((s) => s.loadSession);
  const [historyOpen, setHistoryOpen] = useState(false);
  return (
    <header className="relative flex h-12 shrink-0 items-center justify-between gap-3 border-b border-outline-variant px-6">
      <div className="flex min-w-0 items-center gap-2.5">
        <h1 className="text-[14px] font-semibold text-on-surface">Agent</h1>
        <span className="ui-meta flex items-center gap-1.5 truncate">
          <span
            className={`size-1.5 rounded-full ${busy ? "animate-pulse bg-tertiary" : "bg-primary"}`}
            aria-hidden
          />
          {busy ? "Working…" : "Ready · acts with your approval"}
        </span>
      </div>
      <div className="flex items-center gap-1">
        <button
          type="button"
          onClick={() => setHistoryOpen((v) => !v)}
          disabled={sessions.length === 0}
          aria-label="Past sessions"
          aria-expanded={historyOpen}
          className="ui-btn ui-btn-ghost w-8 px-0"
        >
          <span className="material-symbols-outlined text-[18px]" aria-hidden>
            history
          </span>
        </button>
        <button
          type="button"
          onClick={onNew}
          disabled={!hasSession}
          className="ui-btn ui-btn-secondary ui-btn-sm"
        >
          <span className="material-symbols-outlined !text-[16px]" aria-hidden>
            add
          </span>
          New chat
        </button>
        {historyOpen ? (
          <div
            role="menu"
            className="ui-panel absolute right-0 top-full z-10 mt-1 max-h-80 w-72 overflow-y-auto"
          >
            {sessions.length === 0 ? (
              <p className="ui-meta px-4 py-3">No past chats yet.</p>
            ) : (
              <ul className="ui-list">
                {sessions.map((s) => (
                  <li key={s.id}>
                    <button
                      type="button"
                      role="menuitem"
                      onClick={() => {
                        setHistoryOpen(false);
                        void loadSession(s.id);
                      }}
                      className="ui-row-hover block w-full px-4 py-2 text-left"
                    >
                      <p className="truncate text-[13.5px] text-on-surface">
                        {s.title || "Untitled chat"}
                      </p>
                      <p className="ui-meta ui-num text-[12px]">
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

const HUB_CHIPS: Array<{ icon: string; text: string }> = [
  { icon: "receipt_long", text: "Show my last 5 transactions" },
  { icon: "storefront", text: "What did I spend at Starbucks this month?" },
  { icon: "restaurant", text: "How much did I spend on food last month?" },
  { icon: "payments", text: "Summarise my income for May" },
];

function EmptyHub({ onSuggest }: { onSuggest: (text: string) => void }) {
  const { user } = useUser();
  return (
    <div className="my-auto flex w-full flex-col gap-8 py-12">
      <div className="flex flex-col items-start gap-4">
        <BrandMark size={36} wordmark={false} />
        <div>
          <h2 className="text-[22px] font-semibold tracking-[-0.02em] text-on-surface">
            Hi {user?.first_name ?? "there"}, what should I take care of?
          </h2>
          <p className="mt-1.5 text-[14px] text-on-surface-variant">
            Ask in plain words. I&apos;ll look things up, draft changes, and ask
            before anything is saved.
          </p>
        </div>
      </div>

      <div>
        <p className="ui-label mb-2">Try asking</p>
        <div className="grid w-full grid-cols-1 gap-2 sm:grid-cols-2">
          {HUB_CHIPS.map((chip) => (
            <button
              key={chip.text}
              type="button"
              onClick={() => onSuggest(chip.text)}
              className="group flex items-center gap-3 rounded-lg border border-outline-variant bg-surface-container px-3.5 py-3 text-left transition-colors hover:border-outline hover:bg-surface-container-high"
            >
              <span className="material-symbols-outlined text-[18px] text-on-surface-variant" aria-hidden>
                {chip.icon}
              </span>
              <span className="min-w-0 flex-1 text-[13.5px] text-on-surface">{chip.text}</span>
              <span
                className="material-symbols-outlined text-[16px] text-on-surface-variant opacity-0 transition-opacity group-hover:opacity-100"
                aria-hidden
              >
                arrow_forward
              </span>
            </button>
          ))}
        </div>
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
    <section className="ui-panel w-full text-left">
      <div className="ui-panel-header">
        <h3 className="ui-panel-title">Recent actions</h3>
      </div>
      <ul className="ui-list">
        {actions.map((a) => (
          <li key={a.id} className="ui-row justify-between py-2.5">
            <span className="min-w-0 truncate text-[13.5px] text-on-surface">
              {summarizeAction(a)}
            </span>
            <span className="ui-meta ui-num shrink-0">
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

// -------------------------------------------------------------- chat list

function ChatList({
  messages,
  currentTurn,
}: {
  messages: AgentMessage[];
  currentTurn: ReturnType<typeof useAgentStore.getState>["currentTurn"];
}) {
  return (
    <div className="flex flex-col gap-6 py-8">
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
      <div className="max-w-[75%] self-end rounded-2xl rounded-br-md border border-outline-variant bg-surface-container-high px-4 py-2.5 text-on-surface">
        <p className="whitespace-pre-wrap text-[14.5px] leading-relaxed">
          {message.content}
        </p>
      </div>
    );
  }
  return (
    <div className="flex w-full gap-3 self-start">
      <AgentAvatar />
      <div className="flex min-w-0 flex-1 flex-col gap-3">
        {message.toolSteps.length > 0 ? (
          <ThinkingTrace steps={message.toolSteps} />
        ) : null}
        <ChartSteps steps={message.toolSteps} />
        <ExportSteps steps={message.toolSteps} />
        {message.proposals.map((p) => (
          <ProposalCardView key={p.proposalId} proposal={p} />
        ))}
        {message.content ? (
          <ReplyText text={message.content} />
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
    <div className="flex w-full gap-3 self-start">
      <AgentAvatar />
      <div className="flex min-w-0 flex-1 flex-col gap-3">
        {turn.toolSteps.length > 0 ? (
          <ThinkingTrace steps={turn.toolSteps} active />
        ) : null}
        <ChartSteps steps={turn.toolSteps} />
        <ExportSteps steps={turn.toolSteps} />
        {turn.proposals.map((p) => (
          <ProposalCardView key={p.proposalId} proposal={p} />
        ))}
        {turn.text ? (
          <ReplyText text={turn.text} streaming />
        ) : turn.toolSteps.length === 0 && !turn.error ? (
          <p className="ui-meta flex h-7 items-center gap-1" aria-label="Thinking">
            <span className="size-1.5 animate-bounce rounded-full bg-on-surface-variant [animation-delay:-0.3s]" />
            <span className="size-1.5 animate-bounce rounded-full bg-on-surface-variant [animation-delay:-0.15s]" />
            <span className="size-1.5 animate-bounce rounded-full bg-on-surface-variant" />
          </p>
        ) : null}
        {turn.error ? (
          <p className="flex items-center gap-2 rounded-lg border border-error/30 bg-error-container px-3 py-2 text-[13px] text-on-error-container">
            <span className="material-symbols-outlined text-[16px]" aria-hidden>
              error
            </span>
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
    <div className="ui-panel ui-meta px-4 py-3">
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
        className="ui-btn ui-btn-secondary ui-btn-sm self-start"
      >
        <span
          className={`material-symbols-outlined text-[16px] text-on-surface-variant ${busy ? "animate-spin" : ""}`}
          aria-hidden
        >
          {busy ? "progress_activity" : "download"}
        </span>
        <span>
          {descriptor.label ?? `Download ${descriptor.format.toUpperCase()}`}
        </span>
      </button>
      {failed ? (
        <p className="text-[12.5px] text-error">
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
    case "model_quota_daily":
      return "The agent is at its daily limit. Please try again later.";
    case "model_rate_limited":
      return "The agent is busy right now. Please try again in a minute.";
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

// Agent replies are plain text, but the reply prompt asks for "- item"
// lines when listing several things: render those as a real list so a
// five-transaction answer doesn't read as a wall of dashes.
function ReplyText({ text, streaming = false }: { text: string; streaming?: boolean }) {
  const blocks: Array<{ kind: "p"; text: string } | { kind: "ul"; items: string[] }> = [];
  for (const raw of text.split("\n")) {
    const line = raw.trimEnd();
    const bullet = /^\s*[-•*]\s+(.*)$/.exec(line);
    const last = blocks[blocks.length - 1];
    if (bullet) {
      if (last?.kind === "ul") last.items.push(bullet[1]);
      else blocks.push({ kind: "ul", items: [bullet[1]] });
    } else if (line.trim() === "") {
      continue;
    } else if (last?.kind === "p") {
      last.text += `\n${line}`;
    } else {
      blocks.push({ kind: "p", text: line });
    }
  }
  return (
    <div className="flex flex-col gap-2 text-[14.5px] leading-7 text-on-surface">
      {blocks.map((b, i) =>
        b.kind === "p" ? (
          <p key={i} className="whitespace-pre-wrap">
            {b.text}
          </p>
        ) : (
          <ul key={i} className="ml-1 flex flex-col">
            {b.items.map((item, j) => (
              <li key={j} className="flex gap-2.5">
                <span className="mt-[11px] size-1 shrink-0 rounded-full bg-on-surface-variant" aria-hidden />
                <span className="ui-num">{item}</span>
              </li>
            ))}
          </ul>
        ),
      )}
      {streaming ? (
        <span className="inline-block h-4 w-1.5 animate-pulse bg-on-surface-variant" aria-hidden />
      ) : null}
    </div>
  );
}

function AgentAvatar() {
  return (
    <span className="mt-0.5 shrink-0" aria-hidden>
      <BrandMark size={26} wordmark={false} />
    </span>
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
    <div className="ui-panel overflow-hidden">
      <button
        type="button"
        onClick={() => setExpanded((v) => !v)}
        className="ui-meta flex h-8 w-full items-center justify-between px-3 transition-colors hover:bg-surface-container-high"
      >
        <span>{label}</span>
        <span className="material-symbols-outlined text-[16px]" aria-hidden>
          {expanded ? "expand_less" : "expand_more"}
        </span>
      </button>
      {expanded ? (
        <ul className="ui-list border-t border-outline-variant">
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
    <div className="flex items-center gap-2.5 px-3 py-2">
      <StepIcon status={step.status} />
      <div className="min-w-0 flex-1">
        <p className="truncate text-[13px] text-on-surface">
          {step.stepSummary || step.name}
        </p>
        {step.resultSummary ? (
          <p className="ui-meta truncate text-[12.5px]">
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
        className="material-symbols-outlined animate-spin text-[16px] text-on-surface-variant"
        aria-hidden
      >
        progress_activity
      </span>
    );
  }
  if (status === "ok") {
    return (
      <span
        className="material-symbols-outlined text-[16px] text-on-surface-variant"
        aria-hidden
      >
        check_circle
      </span>
    );
  }
  return (
    <span
      className="material-symbols-outlined text-[16px] text-error"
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
    >
      <div className="rounded-xl border border-outline-variant bg-surface-container transition-colors focus-within:border-outline" style={{ boxShadow: "var(--shadow-1)" }}>
        <textarea
          value={value}
          onChange={(e) => onChange(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter" && !e.shiftKey) {
              e.preventDefault();
              onSubmit();
            }
          }}
          placeholder="Ask about your money, or tell me what to change…"
          rows={2}
          disabled={disabled}
          // Grows with the text up to max-h, then scrolls.
          style={{ fieldSizing: "content" } as React.CSSProperties}
          className="block max-h-48 min-h-[3.25rem] w-full resize-none bg-transparent px-4 pt-3 text-[14.5px] leading-6 text-on-surface outline-none placeholder:text-on-surface-variant"
        />
        <div className="flex items-center justify-between gap-3 px-3 pb-2.5 pt-1">
          <p className="ui-meta truncate pl-1 text-[12px]">
            <kbd className="font-sans">Enter</kbd> to send ·{" "}
            <kbd className="font-sans">Shift + Enter</kbd> for a new line
          </p>
          <button
            type="submit"
            disabled={!canSend}
            className="ui-btn ui-btn-primary w-8 shrink-0 px-0"
            aria-label="Send"
          >
            <span className="material-symbols-outlined !text-[18px]" aria-hidden>
              arrow_upward
            </span>
          </button>
        </div>
      </div>
      <p className="ui-meta mt-2 text-center text-[12px]">
        Fivo drafts changes for you. Nothing is saved until you confirm.
      </p>
    </form>
  );
}
