"use client";

import {
  createChatSession,
  listChatMessages,
  listChatSessions,
  postChatMessage,
  streamAssistantReply,
  type ChatMessageResponse,
} from "@fivo/api";
import { useCallback, useEffect, useRef, useState } from "react";

import { useVoice } from "@/components/voice-provider";

type UiMessage = ChatMessageResponse & { pending?: boolean };

export default function AssistantPage() {
  const [sessionId, setSessionId] = useState<string | null>(null);
  const [messages, setMessages] = useState<UiMessage[]>([]);
  const [input, setInput] = useState("");
  const [sending, setSending] = useState(false);
  const [streamError, setStreamError] = useState<string | null>(null);
  const { openVoice } = useVoice();
  const scrollRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    let alive = true;
    (async () => {
      try {
        const sessions = await listChatSessions();
        if (!alive) return;
        if (sessions.length > 0) {
          const sid = sessions[0].id;
          setSessionId(sid);
          const { messages: msgs } = await listChatMessages(sid);
          if (alive) setMessages(msgs);
        }
      } catch {
        // unauthenticated or network error — auth guard redirects from layout
      }
    })();
    return () => {
      alive = false;
    };
  }, []);

  // Extracted so the dependency is a plain value the linter can check —
  // streaming deltas mutate the last message's content in place, so
  // messages.length alone wouldn't re-trigger the scroll.
  const lastMessageContent = messages[messages.length - 1]?.content;

  useEffect(() => {
    const el = scrollRef.current;
    if (el && typeof el.scrollTo === "function") {
      el.scrollTo({ top: el.scrollHeight, behavior: "smooth" });
    }
  }, [messages.length, lastMessageContent]);

  const ensureSession = useCallback(async (): Promise<string> => {
    if (sessionId) return sessionId;
    const created = await createChatSession(null);
    setSessionId(created.id);
    return created.id;
  }, [sessionId]);

  const submitText = useCallback(
    async (rawText: string) => {
      const content = rawText.trim();
      if (!content || sending) return;
      setSending(true);
      setStreamError(null);

      const sid = await ensureSession().catch((err: Error) => {
        setStreamError(err.message);
        return null;
      });
      if (!sid) {
        setSending(false);
        return;
      }

      const optimisticUser: UiMessage = {
        id: `local-user-${Date.now()}`,
        session_id: sid,
        role: "user",
        content,
        visualization_data: null,
        created_at: new Date().toISOString(),
      };
      const placeholderAssistant: UiMessage = {
        id: `local-assistant-${Date.now()}`,
        session_id: sid,
        role: "assistant",
        content: "",
        visualization_data: null,
        created_at: new Date().toISOString(),
        pending: true,
      };
      setMessages((prev) => [...prev, optimisticUser, placeholderAssistant]);
      setInput("");

      try {
        await postChatMessage(sid, content);
        await streamAssistantReply(sid, {
          onDelta: (text) => {
            setMessages((prev) =>
              prev.map((m) =>
                m.id === placeholderAssistant.id
                  ? { ...m, content: m.content + text }
                  : m,
              ),
            );
          },
          onDone: (messageId) => {
            setMessages((prev) =>
              prev.map((m) =>
                m.id === placeholderAssistant.id
                  ? { ...m, id: messageId, pending: false }
                  : m,
              ),
            );
          },
          onError: (msg) => {
            setStreamError(msg);
          },
        });
      } catch (err) {
        setStreamError(err instanceof Error ? err.message : "Stream failed");
      } finally {
        setSending(false);
      }
    },
    [ensureSession, sending],
  );

  const submit = useCallback(() => submitText(input), [submitText, input]);

  const openVoiceForChat = useCallback(() => {
    openVoice({
      mode: "chat",
      onTranscript: (text) => {
        void submitText(text);
      },
    });
  }, [openVoice, submitText]);

  const [attachInfoOpen, setAttachInfoOpen] = useState(false);
  useEffect(() => {
    if (!attachInfoOpen) return;
    const t = setTimeout(() => setAttachInfoOpen(false), 4000);
    return () => clearTimeout(t);
  }, [attachInfoOpen]);

  return (
    <div className="flex flex-col h-[calc(100vh-3.5rem)] -mt-5 -mx-4 md:-mt-6 md:-mx-8">
      <div className="flex h-12 shrink-0 items-center gap-3 border-b border-outline-variant px-8">
        <h1 className="text-[14px] font-semibold text-on-surface">
          AI Assistant
        </h1>
        <span className="ui-meta">{sending ? "Replying…" : "Ready"}</span>
      </div>

      <div
        ref={scrollRef}
        data-testid="assistant-scroll"
        className="flex-1 overflow-y-auto px-8 py-6"
      >
        <div className="mx-auto flex max-w-3xl flex-col gap-5">
          {messages.length === 0 && (
            <div className="py-10 text-center">
              <p className="text-[14px] font-medium text-on-surface">
                No messages yet
              </p>
              <p className="ui-meta mt-1">
                Ask anything about your finances to get started.
              </p>
            </div>
          )}
          {messages.map((msg) =>
            msg.role === "user" ? (
              <UserMessage key={msg.id} content={msg.content} />
            ) : (
              <AssistantMessage
                key={msg.id}
                content={msg.content}
                pending={msg.pending}
              />
            ),
          )}
          {streamError && (
            <div className="text-center text-[13px] text-error">
              {streamError}
            </div>
          )}
        </div>
      </div>

      <div className="shrink-0 border-t border-outline-variant bg-background px-8 py-4">
        <div className="relative mx-auto max-w-3xl">
          <form
            onSubmit={(e) => {
              e.preventDefault();
              void submit();
            }}
            className="ui-panel flex items-center gap-2 px-2 py-1.5 transition-colors focus-within:border-outline"
          >
            <div className="relative">
              <button
                type="button"
                onClick={() => setAttachInfoOpen((v) => !v)}
                aria-label="Attach file (coming soon)"
                data-testid="assistant-attach"
                className="ui-btn ui-btn-ghost w-8 px-0"
              >
                <span className="material-symbols-outlined text-[18px]">
                  attachment
                </span>
              </button>
              {attachInfoOpen && (
                <div
                  data-testid="assistant-attach-popover"
                  className="ui-panel absolute bottom-full left-0 z-50 mb-2 w-64 px-3 py-2.5"
                >
                  <p className="ui-meta leading-relaxed">
                    File attachments are coming. For now, type or use voice to
                    describe what you want to ask.
                  </p>
                </div>
              )}
            </div>
            <input
              data-testid="assistant-input"
              type="text"
              value={input}
              onChange={(e) => setInput(e.target.value)}
              placeholder="Ask anything about your finances..."
              disabled={sending}
              className="h-8 min-w-0 flex-1 border-none bg-transparent px-1 text-[14px] text-on-surface outline-none placeholder:text-on-surface-variant focus:ring-0 disabled:opacity-50"
            />
            <button
              type="button"
              onClick={openVoiceForChat}
              aria-label="Ask by voice"
              data-testid="assistant-mic"
              className="ui-btn ui-btn-secondary w-8 px-0"
            >
              <span className="material-symbols-outlined text-[18px]">mic</span>
            </button>
            <button
              type="submit"
              data-testid="assistant-send"
              aria-label="Send"
              disabled={sending || !input.trim()}
              className="ui-btn ui-btn-primary w-8 px-0"
            >
              <span className="material-symbols-outlined text-[18px]" aria-hidden>
                arrow_upward
              </span>
            </button>
          </form>
        </div>
      </div>
    </div>
  );
}

function UserMessage({ content }: { content: string }) {
  return (
    <div className="flex flex-col items-end" data-testid="message-user">
      <div className="max-w-[80%] rounded-lg bg-on-surface px-3.5 py-2 text-surface">
        <p className="whitespace-pre-wrap text-[14px] leading-relaxed">
          {content}
        </p>
      </div>
    </div>
  );
}

function AssistantMessage({
  content,
  pending,
}: {
  content: string;
  pending?: boolean;
}) {
  return (
    <div className="flex flex-col items-start" data-testid="message-assistant">
      <div className="flex max-w-[90%] gap-3">
        <span
          className="material-symbols-outlined mt-0.5 shrink-0 text-[18px] text-on-surface-variant"
          aria-hidden
        >
          auto_awesome
        </span>
        <p className="min-w-0 flex-1 whitespace-pre-wrap text-[14px] leading-relaxed text-on-surface">
          {content}
          {pending && (
            <span className="ml-1 inline-block h-4 w-1.5 animate-pulse bg-on-surface-variant align-middle" />
          )}
        </p>
      </div>
    </div>
  );
}
