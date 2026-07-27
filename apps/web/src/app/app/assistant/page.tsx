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
    <div className="flex flex-col h-[calc(100vh-5rem)] -mt-10 -mx-10">
      <div className="px-10 py-4 border-b border-outline-variant/30">
        <div className="flex items-center gap-4">
          <span className="text-xs font-label text-on-surface-variant/70 uppercase tracking-widest">
            Workspace
          </span>
          <span className="text-on-surface-variant/60">/</span>
          <span className="text-sm font-semibold text-primary tracking-wide font-headline">
            AI Assistant
          </span>
        </div>
      </div>

      <div
        ref={scrollRef}
        data-testid="assistant-scroll"
        className="flex-1 overflow-y-auto px-10 pt-12 pb-48"
      >
        <div className="max-w-3xl mx-auto space-y-10">
          {messages.length === 0 && (
            <div className="text-center text-on-surface-variant/60 text-sm">
              Ask anything about your finances to get started.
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
            <div className="text-center text-error text-xs">{streamError}</div>
          )}
        </div>
      </div>

      <div className="absolute bottom-0 right-0 w-[calc(100%-16rem)] p-8 bg-gradient-to-t from-surface-container-lowest via-surface-container-lowest to-transparent">
        <div className="max-w-3xl mx-auto relative">
          <form
            onSubmit={(e) => {
              e.preventDefault();
              void submit();
            }}
            className="bg-surface-container rounded-[2rem] p-2 pr-4 pl-6 border border-outline-variant/40 shadow-2xl flex items-center gap-4 group focus-within:border-primary/40 transition-all duration-500"
          >
            <div className="relative">
              <button
                type="button"
                onClick={() => setAttachInfoOpen((v) => !v)}
                aria-label="Attach file (coming soon)"
                data-testid="assistant-attach"
                className="text-on-surface-variant/70 group-focus-within:text-primary hover:text-on-surface transition-colors cursor-pointer flex items-center"
              >
                <span className="material-symbols-outlined">attachment</span>
              </button>
              {attachInfoOpen && (
                <div
                  data-testid="assistant-attach-popover"
                  className="absolute bottom-full left-0 mb-3 w-64 bg-surface-container-high border border-outline-variant/50 rounded-xl shadow-2xl p-3 z-50"
                >
                  <p className="text-[11px] text-on-surface leading-relaxed">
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
              className="flex-1 bg-transparent border-none focus:ring-0 text-on-surface placeholder-on-surface-variant/60 text-[15px] outline-none disabled:opacity-50"
            />
            <div className="flex items-center gap-3">
              <button
                type="submit"
                data-testid="assistant-send"
                disabled={sending || !input.trim()}
                className="text-xs font-bold uppercase tracking-widest text-primary disabled:opacity-30"
              >
                Send
              </button>
              <button
                type="button"
                onClick={openVoiceForChat}
                aria-label="Ask by voice"
                data-testid="assistant-mic"
                className="w-12 h-12 rounded-full bg-gradient-to-br from-primary to-primary-container flex items-center justify-center shadow-lg shadow-primary/20 hover:scale-105 active:scale-90 transition-all cursor-pointer relative"
              >
                <span
                  className="material-symbols-outlined text-on-primary text-2xl"
                  style={{ fontVariationSettings: "'FILL' 1" }}
                >
                  mic
                </span>
              </button>
            </div>
          </form>
        </div>
      </div>
    </div>
  );
}

function UserMessage({ content }: { content: string }) {
  return (
    <div className="flex flex-col items-end" data-testid="message-user">
      <div className="max-w-[80%] bg-primary-container/20 border border-primary/10 rounded-2xl rounded-tr-none p-5 shadow-2xl">
        <p className="text-on-surface font-body leading-relaxed whitespace-pre-wrap">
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
      <div className="flex gap-4 max-w-[90%]">
        <div className="flex-shrink-0 w-10 h-10 rounded-xl bg-surface-container-highest flex items-center justify-center border border-outline-variant/40 shadow-lg">
          <span
            className="material-symbols-outlined text-primary text-xl"
            style={{ fontVariationSettings: "'FILL' 1" }}
          >
            auto_awesome
          </span>
        </div>

        <div className="space-y-6 flex-1">
          <div className="bg-surface-container-low rounded-2xl rounded-tl-none p-6 border border-outline-variant/30">
            <p className="text-on-surface leading-relaxed text-[15px] whitespace-pre-wrap">
              {content}
              {pending && (
                <span className="ml-1 inline-block w-2 h-4 align-middle bg-primary/60 animate-pulse" />
              )}
            </p>
          </div>
        </div>
      </div>
    </div>
  );
}
