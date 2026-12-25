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
  // What this box last searched for: only its own new text starts a search.
  const searched = useRef(query);

  // Search as the user types, once they pause.
  useEffect(() => {
    const q = search.trim();
    if (q === searched.current) return;
    const t = setTimeout(() => {
      searched.current = q;
      void loadSessions(q).catch(() => undefined);
    }, SEARCH_WAIT_MS);
    return () => clearTimeout(t);
  }, [search, loadSessions]);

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
                      // Gone since the list was read (another tab): read it again.
                      loadSession(s.id, { force: true }).catch(
                        () => void loadSessions().catch(() => undefined),
                      );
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
  const [mode, setModeRaw] = useState<"view" | "menu" | "rename" | "delete">("view");
  const [title, setTitle] = useState(chat.title ?? "");
  const [error, setError] = useState<string | null>(null);
  const inputRef = useRef<HTMLInputElement | null>(null);
  const triggerRef = useRef<HTMLButtonElement | null>(null);
  const menuRef = useRef<HTMLDivElement | null>(null);
  const keepRef = useRef<HTMLButtonElement | null>(null);
  const wasOpen = useRef(false);
  // Closed because focus or a click went elsewhere: leave focus there.
  const leftAlone = useRef(false);
  const closeQuietly = () => {
    leftAlone.current = true;
    setModeRaw("view");
  };

  // Each mode starts clean; leaving one puts focus back on the row's button.
  const setMode = (next: typeof mode) => {
    setError(null);
    setModeRaw(next);
  };

  useEffect(() => {
    if (mode === "rename") {
      inputRef.current?.focus();
      inputRef.current?.select();
    } else if (mode === "delete") {
      keepRef.current?.focus();
    } else if (mode === "menu") {
      menuRef.current?.querySelector("button")?.focus();
    } else if (wasOpen.current && !leftAlone.current) {
      triggerRef.current?.focus();
    }
    leftAlone.current = false;
    wasOpen.current = mode !== "view";
  }, [mode]);

  // The menu closes on Escape or a click anywhere else.
  useEffect(() => {
    if (mode !== "menu") return;
    // Escape inside the menu is handled on the menu itself (so a sheet
    // around it stays open); this catches it with focus elsewhere.
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape" && !menuRef.current?.contains(e.target as Node)) setModeRaw("view");
    };
    const onDown = (e: MouseEvent) => {
      const t = e.target as Node;
      if (!menuRef.current?.contains(t) && !triggerRef.current?.contains(t)) closeQuietly();
    };
    document.addEventListener("keydown", onKey);
    document.addEventListener("mousedown", onDown);
    return () => {
      document.removeEventListener("keydown", onKey);
      document.removeEventListener("mousedown", onDown);
    };
  }, [mode]);

  const [saving, setSaving] = useState(false);
  const save = async () => {
    const next = title.trim();
    if (saving) return;
    if (!next || next === chat.title) return setMode("view");
    setSaving(true);
    try {
      await renameSession(chat.id, next);
      setMode("view");
    } catch {
      setError("Couldn't rename the chat. Try again.");
    } finally {
      setSaving(false);
    }
  };

  if (mode === "rename") {
    return (
      <li
        className="rounded-lg bg-surface-container px-2 py-2"
        onKeyDown={(e) => {
          if (e.key !== "Escape") return;
          e.stopPropagation(); // the sheet stays open
          setMode("view");
        }}
      >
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
            className="ui-input min-w-0 flex-1"
          />
          <button type="submit" disabled={saving} className="ui-btn ui-btn-primary ui-btn-sm">
            {saving ? "Saving…" : "Save"}
          </button>
        </form>
        {error && <p className="mt-1 text-[12px] text-error">{error}</p>}
      </li>
    );
  }

  if (mode === "delete") {
    return (
      <li
        className="rounded-lg bg-surface-container px-3 py-2.5"
        onKeyDown={(e) => {
          if (e.key !== "Escape") return;
          e.stopPropagation(); // the sheet stays open
          setMode("view");
        }}
      >
        <p className="text-[13px] text-on-surface">Delete “{chat.title || "Untitled chat"}”?</p>
        <p className="ui-meta mt-0.5 text-[12px]">
          Its messages, drafts, notes and recent actions go. Transactions and budgets already
          saved from it stay.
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
          <button
            ref={keepRef}
            type="button"
            onClick={() => setMode("view")}
            className="ui-btn ui-btn-ghost ui-btn-sm"
          >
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
    <li
      className="group relative"
      // Focus leaving the row closes its menu (Tab past Delete). A blur
      // with nowhere to go is a click (Safari doesn't focus a clicked
      // button): the click handler above closes the menu for clicks
      // outside it, and one on Delete must still land.
      onBlur={(e) => {
        const to = e.relatedTarget as Node | null;
        if (mode === "menu" && to && !e.currentTarget.contains(to)) {
          closeQuietly();
        }
      }}
    >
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
        ref={triggerRef}
        type="button"
        onClick={() => setMode(mode === "menu" ? "view" : "menu")}
        onKeyDown={(e) => {
          if (e.key !== "Escape" || mode !== "menu") return;
          e.stopPropagation(); // closes the menu, not the sheet around it
          setMode("view");
        }}
        aria-label={`More for ${chat.title || "this chat"}`}
        aria-expanded={mode === "menu"}
        className={`ui-btn ui-btn-ghost absolute right-1 top-2 w-7 px-0 ${
          mode === "menu" || active
            ? ""
            : "opacity-0 focus-visible:opacity-100 group-hover:opacity-100 [@media(hover:none)]:opacity-100"
        }`}
      >
        <span className="material-symbols-outlined text-[18px]" aria-hidden>
          more_horiz
        </span>
      </button>
      {mode === "menu" && (
        <div
          ref={menuRef}
          onKeyDown={(e) => {
            if (e.key !== "Escape") return;
            e.stopPropagation(); // the sheet stays open
            setMode("view");
          }}
          className="ui-panel absolute right-1 top-10 z-20 w-36 py-1"
        >
          <button
            type="button"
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
