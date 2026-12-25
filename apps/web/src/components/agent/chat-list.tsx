"use client";

/**
 * The chat list (D5): every Assistant chat, newest first, grouped by day,
 * with search, rename and delete. A rail beside the chat on wide screens,
 * a sheet over it on narrower ones (the page decides which).
 */
import { useEffect, useRef, useState } from "react";

import type { AgentSessionResponse } from "@fivo/api";
import { useAgentStore } from "@fivo/store";

const SEARCH_WAIT_MS = 300;

export function ChatHistory({ onPicked }: { onPicked?: () => void }) {
  const sessions = useAgentStore((s) => s.sessions);
  const sessionId = useAgentStore((s) => s.sessionId);
  const query = useAgentStore((s) => s.sessionsQuery);
  const hasMore = useAgentStore((s) => s.sessionsHasMore);
  const loadSessions = useAgentStore((s) => s.loadSessions);
  const loadMoreSessions = useAgentStore((s) => s.loadMoreSessions);
  const loadSession = useAgentStore((s) => s.loadSession);
  const newSession = useAgentStore((s) => s.newSession);

  const [search, setSearch] = useState(query);
  const [loadingMore, setLoadingMore] = useState(false);

  // Search as the user types, once they pause.
  useEffect(() => {
    if (search.trim() === query) return;
    const t = setTimeout(() => void loadSessions(search).catch(() => undefined), SEARCH_WAIT_MS);
    return () => clearTimeout(t);
  }, [search, query, loadSessions]);

  const groups = groupByDay(sessions);

  return (
    <nav aria-label="Chats" className="flex min-h-0 flex-1 flex-col">
      <div className="flex shrink-0 flex-col gap-2 p-3">
        <button
          type="button"
          onClick={() => {
            newSession();
            onPicked?.();
          }}
          disabled={!sessionId}
          className="ui-btn ui-btn-secondary w-full justify-start"
        >
          <span className="material-symbols-outlined !text-[18px]" aria-hidden>
            add
          </span>
          New chat
        </button>
        <label className="relative block">
          <span className="sr-only">Search chats</span>
          <span
            className="material-symbols-outlined pointer-events-none absolute left-2.5 top-1/2 -translate-y-1/2 text-[18px] text-on-surface-variant"
            aria-hidden
          >
            search
          </span>
          <input
            type="search"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Search chats"
            className="ui-input w-full pl-9"
          />
        </label>
      </div>

      <div className="min-h-0 flex-1 overflow-y-auto px-2 pb-3">
        {sessions.length === 0 ? (
          <p className="ui-meta px-3 py-6 text-center">
            {query ? `No chats match “${query}”.` : "No chats yet. Ask something to start one."}
          </p>
        ) : (
          groups.map(([label, rows]) => (
            <section key={label} className="mb-2">
              <h3 className="ui-meta px-3 pb-1 pt-3 text-[12px] font-medium">{label}</h3>
              <ul className="flex flex-col gap-0.5">
                {rows.map((s) => (
                  <ChatRow
                    key={s.id}
                    chat={s}
                    active={s.id === sessionId}
                    onOpen={() => {
                      void loadSession(s.id);
                      onPicked?.();
                    }}
                  />
                ))}
              </ul>
            </section>
          ))
        )}
        {hasMore && (
          <button
            type="button"
            onClick={() => {
              setLoadingMore(true);
              void loadMoreSessions().finally(() => setLoadingMore(false));
            }}
            disabled={loadingMore}
            className="ui-btn ui-btn-ghost ui-btn-sm mx-auto mt-2 flex"
          >
            {loadingMore ? "Loading…" : "Show older chats"}
          </button>
        )}
      </div>
    </nav>
  );
}

function ChatRow({
  chat,
  active,
  onOpen,
}: {
  chat: AgentSessionResponse;
  active: boolean;
  onOpen: () => void;
}) {
  const renameSession = useAgentStore((s) => s.renameSession);
  const deleteSession = useAgentStore((s) => s.deleteSession);
  const [mode, setMode] = useState<"view" | "menu" | "rename" | "delete">("view");
  const [title, setTitle] = useState(chat.title ?? "");
  const [error, setError] = useState<string | null>(null);
  const inputRef = useRef<HTMLInputElement | null>(null);

  useEffect(() => {
    if (mode === "rename") inputRef.current?.select();
  }, [mode]);

  const save = async () => {
    const next = title.trim();
    if (!next || next === chat.title) return setMode("view");
    try {
      await renameSession(chat.id, next);
      setMode("view");
    } catch {
      setError("Couldn't rename the chat. Try again.");
    }
  };

  if (mode === "rename") {
    return (
      <li className="rounded-lg bg-surface-container px-2 py-2">
        <form
          onSubmit={(e) => {
            e.preventDefault();
            void save();
          }}
          className="flex items-center gap-1"
        >
          <label className="sr-only" htmlFor={`rename-${chat.id}`}>
            Chat title
          </label>
          <input
            id={`rename-${chat.id}`}
            ref={inputRef}
            value={title}
            maxLength={200}
            onChange={(e) => setTitle(e.target.value)}
            onKeyDown={(e) => e.key === "Escape" && setMode("view")}
            className="ui-input min-w-0 flex-1"
          />
          <button type="submit" className="ui-btn ui-btn-primary ui-btn-sm">
            Save
          </button>
        </form>
        {error && <p className="mt-1 text-[12px] text-error">{error}</p>}
      </li>
    );
  }

  if (mode === "delete") {
    return (
      <li className="rounded-lg bg-surface-container px-3 py-2.5">
        <p className="text-[13px] text-on-surface">Delete “{chat.title || "Untitled chat"}”?</p>
        <p className="ui-meta mt-0.5 text-[12px]">
          Its messages, drafts and notes go. Anything already saved from it stays.
        </p>
        <div className="mt-2 flex gap-2">
          <button
            type="button"
            onClick={() =>
              void deleteSession(chat.id).catch(() => setError("Couldn't delete the chat. Try again."))
            }
            className="ui-btn ui-btn-danger ui-btn-sm"
          >
            Delete chat
          </button>
          <button type="button" onClick={() => setMode("view")} className="ui-btn ui-btn-ghost ui-btn-sm">
            Keep it
          </button>
        </div>
        {error && <p className="mt-1 text-[12px] text-error">{error}</p>}
      </li>
    );
  }

  const meta = [
    timeLabel(chat.updated_at),
    chat.drafts_waiting ? `${chat.drafts_waiting} draft${chat.drafts_waiting > 1 ? "s" : ""} waiting` : null,
    chat.notes ? `${chat.notes} note${chat.notes > 1 ? "s" : ""}` : null,
  ].filter(Boolean);

  return (
    <li className="group relative">
      <button
        type="button"
        onClick={onOpen}
        aria-current={active ? "true" : undefined}
        className={`block w-full rounded-lg px-3 py-2 pr-9 text-left transition-colors ${
          active ? "bg-surface-container-high" : "hover:bg-surface-container"
        }`}
      >
        <p className="truncate text-[13.5px] font-medium text-on-surface">
          {chat.title || "Untitled chat"}
        </p>
        {(chat.match || chat.preview) && (
          <p className="truncate text-[12.5px] text-on-surface-variant">{chat.match || chat.preview}</p>
        )}
        <p className="ui-meta ui-num text-[11.5px]">{meta.join(" · ")}</p>
      </button>
      <button
        type="button"
        onClick={() => setMode(mode === "menu" ? "view" : "menu")}
        aria-label={`More for ${chat.title || "this chat"}`}
        aria-haspopup="menu"
        aria-expanded={mode === "menu"}
        className={`ui-btn ui-btn-ghost absolute right-1 top-2 w-7 px-0 ${
          mode === "menu" ? "" : "opacity-0 focus-visible:opacity-100 group-hover:opacity-100"
        }`}
      >
        <span className="material-symbols-outlined text-[18px]" aria-hidden>
          more_horiz
        </span>
      </button>
      {mode === "menu" && (
        <div role="menu" className="ui-panel absolute right-1 top-10 z-20 w-36 py-1">
          <button
            type="button"
            role="menuitem"
            onClick={() => {
              setTitle(chat.title ?? "");
              setMode("rename");
            }}
            className="ui-row-hover flex w-full items-center gap-2 px-3 py-1.5 text-left text-[13px]"
          >
            <span className="material-symbols-outlined text-[16px]" aria-hidden>
              edit
            </span>
            Rename
          </button>
          <button
            type="button"
            role="menuitem"
            onClick={() => setMode("delete")}
            className="ui-row-hover flex w-full items-center gap-2 px-3 py-1.5 text-left text-[13px] text-error"
          >
            <span className="material-symbols-outlined text-[16px]" aria-hidden>
              delete
            </span>
            Delete
          </button>
        </div>
      )}
    </li>
  );
}

// ------------------------------------------------------------------ dates

function startOfDay(d: Date): number {
  return new Date(d.getFullYear(), d.getMonth(), d.getDate()).getTime();
}

export function groupByDay(
  rows: AgentSessionResponse[],
  now: Date = new Date(),
): Array<[string, AgentSessionResponse[]]> {
  const today = startOfDay(now);
  const day = 86_400_000;
  const out: Array<[string, AgentSessionResponse[]]> = [];
  for (const row of rows) {
    const at = new Date(row.updated_at);
    const d = startOfDay(at);
    const label =
      d >= today
        ? "Today"
        : d >= today - day
          ? "Yesterday"
          : d >= today - 7 * day
            ? "Previous 7 days"
            : d >= today - 30 * day
              ? "Previous 30 days"
              : at.toLocaleDateString(undefined, { month: "long", year: "numeric" });
    const last = out.at(-1);
    if (last && last[0] === label) last[1].push(row);
    else out.push([label, [row]]);
  }
  return out;
}

export function timeLabel(iso: string, now: Date = new Date()): string {
  const at = new Date(iso);
  const days = Math.round((startOfDay(now) - startOfDay(at)) / 86_400_000);
  if (days <= 0) return at.toLocaleTimeString(undefined, { hour: "numeric", minute: "2-digit" });
  if (days === 1) return "Yesterday";
  if (days < 7) return at.toLocaleDateString(undefined, { weekday: "long" });
  return at.toLocaleDateString(undefined, { day: "numeric", month: "short" });
}
