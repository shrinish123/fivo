"use client";

import {
  ApiError,
  commitVoiceCommand,
  parseVoiceCommand,
  transcribeAudio,
  type RecurrenceFrequency,
  type VoiceCommandDraft,
  type VoiceParseResponse,
} from "@fivo/api";
import { useAgentStore } from "@fivo/store";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useRef, useState } from "react";

import { shiftDate, todayInZone } from "@/lib/dates";

type Phase =
  | "idle"
  | "recording"
  | "transcribing"
  | "reviewing"
  | "saving"
  | "discarding"
  | "done"
  | "error";

type Mode = "command" | "chat";

interface VoiceModalProps {
  open: boolean;
  /** "command" (default) creates a transaction. "chat" returns transcript
   *  to the caller for use as a chat message. */
  mode?: Mode;
  onClose: () => void;
  onTransactionCreated?: () => void;
  onTransactionDiscarded?: () => void;
  /** Called when the user confirms the transcript in chat mode. */
  onTranscript?: ((text: string) => void) | null;
}

interface ResultState {
  transcript: string;
  parsed: VoiceParseResponse | null;
}

function todayIso(): string {
  return todayInZone();
}

/** Advance a YYYY-MM-DD date by one cycle of the given recurrence.
 *  Used when the user unchecks "Log first today" — the rule needs to start
 *  firing one cycle from now instead of today, so we don't double-log. */
function nextCycleIso(frequency: RecurrenceFrequency, interval: number): string {
  const today = todayIso();
  switch (frequency) {
    case "daily":
      return shiftDate(today, { days: interval });
    case "weekly":
      return shiftDate(today, { days: 7 * interval });
    case "monthly":
      return shiftDate(today, { months: interval });
    case "yearly":
      return shiftDate(today, { years: interval });
  }
}

export function VoiceModal({
  open,
  mode = "command",
  onClose,
  onTransactionCreated,
  onTransactionDiscarded,
  onTranscript,
}: VoiceModalProps) {
  const [editingTranscript, setEditingTranscript] = useState("");
  const [phase, setPhase] = useState<Phase>("idle");
  const [state, setState] = useState<ResultState>({
    transcript: "",
    parsed: null,
  });
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  // Editable draft. Mirrors the server's draft shape on parse, then the
  // user mutates it locally. On Save, we POST this draft to /voice/commit
  // and the server writes everything in one DB transaction.
  const [draft, setDraft] = useState<{
    merchant_name: string;
    amount: string;
    transaction_type: "expense" | "income";
  } | null>(null);
  // Recurring controls. When the parsed draft had a recurrence, `enabled`
  // starts true. The user can toggle it off (saved draft will have
  // recurrence=null). `logFirst` controls start_date: true=today (logs
  // today's first occurrence), false=next cycle (skip today entirely).
  const [recurringDraft, setRecurringDraft] = useState<{
    enabled: boolean;
    frequency: RecurrenceFrequency;
    interval: string;
    logFirst: boolean;
  } | null>(null);
  const recorderRef = useRef<MediaRecorder | null>(null);
  const chunksRef = useRef<Blob[]>([]);
  const streamRef = useRef<MediaStream | null>(null);

  // P7 hybrid voice routing — low-confidence parses hand off to the
  // agent. We close the modal, route to /app/agent, and auto-send the
  // transcript via the agent store. The store's `sessionId` gets set
  // either by the SSE message.created event or by our explicit
  // pre-seeding from the parse response.
  const router = useRouter();
  const newAgentSession = useAgentStore((s) => s.newSession);
  const agentSetSession = useAgentStore.setState;
  const agentStartTurn = useAgentStore((s) => s.startTurn);

  const handoffToAgent = useCallback(
    (transcript: string, sessionId: string | null | undefined) => {
      // Reset any stale chat state and pin the new session id so the
      // first turn POSTs against the right session.
      newAgentSession();
      if (sessionId) {
        agentSetSession({ sessionId });
      }
      onClose();
      router.push("/app/agent");
      // The /app/agent screen mounts after the push — kick off the turn
      // on the next tick so the page's own newSession() (mount effect)
      // doesn't race-clobber us.
      setTimeout(() => {
        void agentStartTurn(transcript);
      }, 50);
    },
    [agentSetSession, agentStartTurn, newAgentSession, onClose, router],
  );

  useEffect(() => {
    if (!open) return;
    const handler = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        onClose();
        return;
      }
      // Enter shortcuts at the modal level. Skip if focus is on an input or
      // textarea — those have their own form/onKeyDown handlers and we don't
      // want to double-fire.
      if (e.key === "Enter") {
        const tag = (e.target as HTMLElement | null)?.tagName;
        if (tag === "INPUT" || tag === "TEXTAREA") return;
        if (phase === "recording") {
          e.preventDefault();
          const rec = recorderRef.current;
          if (rec && rec.state === "recording") rec.stop();
        } else if (phase === "done" || phase === "error") {
          e.preventDefault();
          onClose();
        }
      }
    };
    window.addEventListener("keydown", handler);
    return () => window.removeEventListener("keydown", handler);
  }, [open, onClose, phase]);

  useEffect(() => {
    if (open) document.body.style.overflow = "hidden";
    else document.body.style.overflow = "";
    return () => {
      document.body.style.overflow = "";
    };
  }, [open]);

  const stopRecorder = useCallback(() => {
    const rec = recorderRef.current;
    if (rec && rec.state !== "inactive") rec.stop();
    streamRef.current?.getTracks().forEach((t) => t.stop());
    streamRef.current = null;
    recorderRef.current = null;
  }, []);

  const startRecording = useCallback(async () => {
    setErrorMsg(null);
    setState({ transcript: "", parsed: null });
    setDraft(null);
    setRecurringDraft(null);
    setEditingTranscript("");
    chunksRef.current = [];
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      streamRef.current = stream;
      const rec = new MediaRecorder(stream);
      recorderRef.current = rec;
      rec.ondataavailable = (e) => {
        if (e.data.size > 0) chunksRef.current.push(e.data);
      };
      rec.onstop = async () => {
        const blob = new Blob(chunksRef.current, {
          type: rec.mimeType || "audio/webm",
        });
        if (blob.size === 0) {
          setPhase("error");
          setErrorMsg("No audio captured. Try again.");
          return;
        }
        setPhase("transcribing");
        try {
          if (mode === "chat") {
            // Chat mode: just transcribe, hand back to caller. No txn
            // creation, no review screen — the chat page handles the rest.
            const t = await transcribeAudio(blob);
            setState({ transcript: t.transcript, parsed: null });
            setEditingTranscript(t.transcript);
            setPhase("reviewing");
            return;
          }
          const parsed = await parseVoiceCommand({ audio: blob });
          setState({ transcript: parsed.transcript, parsed });
          if (parsed.intent === "agent_handoff") {
            handoffToAgent(parsed.transcript, parsed.agent_session_id);
            return;
          }
          if (parsed.draft) {
            const d = parsed.draft;
            setDraft({
              merchant_name: d.merchant_name,
              amount: String(d.amount),
              transaction_type: d.transaction_type,
            });
            // Always seed a recurringDraft so the user can promote a
            // one-off to recurring (mobile parity). When the parser caught
            // a cadence, start enabled with its values; otherwise start
            // disabled with monthly defaults.
            setRecurringDraft({
              enabled: !!d.recurrence,
              frequency: d.recurrence?.frequency ?? "monthly",
              interval: String(d.recurrence?.interval ?? 1),
              logFirst: true,
            });
            setPhase("reviewing");
          } else if (parsed.error) {
            setPhase("error");
            setErrorMsg(parsed.error);
          } else {
            // intent != add_transaction with no error (e.g. "query")
            setPhase("done");
          }
        } catch (err) {
          setPhase("error");
          setErrorMsg(
            err instanceof ApiError ? err.message : "Voice command failed",
          );
        }
      };
      rec.start();
      setPhase("recording");
    } catch (err) {
      setPhase("error");
      setErrorMsg(
        err instanceof Error
          ? `Microphone unavailable: ${err.message}`
          : "Microphone unavailable",
      );
    }
  }, [mode, onTransactionCreated]);

  useEffect(() => {
    if (open && phase === "idle") void startRecording();
    if (!open) {
      stopRecorder();
      setPhase("idle");
      setState({ transcript: "", parsed: null });
      setDraft(null);
      setRecurringDraft(null);
      setEditingTranscript("");
      setErrorMsg(null);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open]);

  const reRecord = useCallback(() => {
    // Parse-then-commit means nothing was written to the DB yet, so
    // re-record is just local state reset + restart recording. No
    // rollback API call needed.
    stopRecorder();
    setPhase("idle");
    setState({ transcript: "", parsed: null });
    setDraft(null);
    setRecurringDraft(null);
    setEditingTranscript("");
    setErrorMsg(null);
    void startRecording();
  }, [startRecording, stopRecorder]);

  const sendChatTranscript = useCallback(() => {
    const text = editingTranscript.trim();
    if (!text) return;
    onTranscript?.(text);
    onClose();
  }, [editingTranscript, onClose, onTranscript]);

  const parsed = state.parsed;
  // Surface a non-null `recurring` reference when the user has the
  // Recurring toggle ON — drives whether the recurring UI panel renders.
  const recurring = recurringDraft?.enabled ? recurringDraft : null;

  const saveEdits = useCallback(async () => {
    if (!draft || !parsed?.draft) return;
    setPhase("saving");
    setErrorMsg(null);
    try {
      const parsedAmt = Number(draft.amount);
      if (!Number.isFinite(parsedAmt) || parsedAmt <= 0) {
        setPhase("reviewing");
        setErrorMsg("Amount must be a positive number.");
        return;
      }

      // Build the final commit draft from local state. recurring=null
      // when toggle is off; otherwise build start_date from logFirst.
      let recurrence: VoiceCommandDraft["recurrence"] = null;
      if (recurringDraft?.enabled) {
        const interval = Math.max(
          1,
          Number.parseInt(recurringDraft.interval, 10) || 1,
        );
        recurrence = {
          frequency: recurringDraft.frequency,
          interval,
          // logFirst = true: start today, server inline-materializes.
          // logFirst = false: start next cycle, no inline materialize
          //   (skips today entirely — for "promote one-off to recurring"
          //   style intent, where the user doesn't want a duplicate
          //   for today).
          start_date: recurringDraft.logFirst
            ? todayIso()
            : nextCycleIso(recurringDraft.frequency, interval),
        };
      }

      const commitDraft: VoiceCommandDraft = {
        ...parsed.draft,
        merchant_name: draft.merchant_name.trim() || parsed.draft.merchant_name,
        amount: parsedAmt,
        transaction_type: draft.transaction_type,
        recurrence,
      };

      await commitVoiceCommand(commitDraft);
      onTransactionCreated?.();
      setPhase("done");
    } catch (err) {
      setPhase("reviewing");
      setErrorMsg(
        err instanceof ApiError ? err.message : "Couldn't save changes",
      );
    }
  }, [draft, onTransactionCreated, parsed, recurringDraft]);

  const discard = useCallback(() => {
    // Nothing was persisted — discard is a pure local-state reset.
    onTransactionDiscarded?.();
    setPhase("done");
    setState({ transcript: state.transcript, parsed: null });
    setDraft(null);
    setRecurringDraft(null);
  }, [onTransactionDiscarded, state.transcript]);

  const handlePrimaryAction = useCallback(() => {
    if (phase === "recording") {
      const rec = recorderRef.current;
      if (rec && rec.state === "recording") rec.stop();
    } else if (phase === "done" || phase === "error") {
      onClose();
    }
  }, [phase, onClose]);

  if (!open) return null;

  const headline =
    phase === "recording"
      ? "Listening..."
      : phase === "transcribing"
        ? "Understanding..."
        : phase === "reviewing"
          ? recurring
            ? "Review recurring rule"
            : "Review transaction"
          : phase === "saving"
            ? "Saving changes..."
            : phase === "discarding"
              ? "Discarding..."
              : phase === "done"
                ? recurring
                  ? "Recurring rule saved"
                  : parsed?.draft
                    ? "Transaction saved"
                    : parsed?.intent === "add_transaction"
                      ? "Discarded"
                      : "Got it"
                : phase === "error"
                  ? "Something went wrong"
                  : "Ready";

  const buttonLabel =
    phase === "recording"
      ? "Tap to finish"
      : phase === "transcribing" || phase === "saving" || phase === "discarding"
        ? "Working..."
        : phase === "done" || phase === "error"
          ? "Close"
          : "Starting...";

  // Status area: waveform, transcript, outcome messages and the mic button.
  // In chat review it would be empty (the editor owns the transcript).
  const showTranscript =
    !!state.transcript &&
    phase !== "recording" &&
    !(mode === "chat" && phase === "reviewing");
  const showStatus = phase !== "reviewing" || showTranscript;

  return (
    <div
      data-testid="voice-modal"
      className="fixed inset-0 z-[100] flex items-center justify-center overflow-y-auto bg-surface-container-lowest/80 p-4 backdrop-blur-sm"
    >
      <div className="ui-panel my-auto flex w-full max-w-lg flex-col text-[14px] text-on-surface">
        <div className="ui-panel-header">
          <div className="min-w-0">
            <h2 data-testid="voice-headline" className="ui-panel-title">
              {headline}
            </h2>
            <p className="ui-meta mt-0.5">Fivo active</p>
          </div>
          <button
            onClick={onClose}
            aria-label="Close voice modal"
            data-testid="voice-modal-close"
            className="ui-btn ui-btn-ghost ui-btn-sm w-7 px-0"
          >
            <span className="material-symbols-outlined" aria-hidden>close</span>
          </button>
        </div>

        {showStatus && (
          <div
            className={`flex flex-col items-center gap-4 px-4 text-center ${
              phase === "reviewing" ? "pt-4" : "py-6"
            }`}
          >
            {(phase === "recording" || phase === "transcribing") && (
              <div className="flex h-12 items-center justify-center gap-1.5">
                {[8, 12, 20, 14, 24, 16, 28, 12, 20, 10, 6].map((h, i) => (
                  <div
                    key={i}
                    className="w-1 rounded-full bg-on-surface-variant"
                    style={{
                      height: `${h * 1.5}px`,
                      animation:
                        phase === "recording"
                          ? `waveform ${0.8 + i * 0.1}s ease-in-out infinite alternate`
                          : undefined,
                      opacity: phase === "recording" ? 0.7 : 0.3,
                    }}
                  />
                ))}
              </div>
            )}

            {/* Transcript line — shown for command-mode results and outside the
                chat-mode editor (which has its own textarea). */}
            {showTranscript && (
              <p
                data-testid="voice-transcript"
                className={`w-full text-[14px] text-on-surface ${
                  phase === "reviewing"
                    ? "rounded-md bg-surface-container-high px-3 py-2 text-left"
                    : ""
                }`}
              >
                “{state.transcript}”
              </p>
            )}

            {/* "Done" state */}
            {phase === "done" && !recurring && (
              <p className="ui-meta">
                {parsed?.draft
                  ? "All set. Your dashboard is updated."
                  : parsed?.intent === "add_transaction"
                    ? "Transaction discarded. You can start fresh whenever."
                    : "Nothing to record — try saying 'spent 432 at Dominos'."}
              </p>
            )}

            {phase === "done" && recurring && (
              <p className="ui-meta">
                Recurring rule saved. Manage it any time from the Recurring page.
              </p>
            )}

            {/* When parse returned no draft (unknown intent, validation error) */}
            {phase === "done" && !parsed?.draft && parsed?.error && (
              <p data-testid="voice-error" className="text-[13px] text-error">
                {parsed.error}
              </p>
            )}

            {phase === "error" && (
              <p data-testid="voice-error" className="text-[13px] text-error">
                {errorMsg}
              </p>
            )}

            {/* Primary action button (mic / close) */}
            {phase !== "reviewing" && (
              <div className="flex flex-col items-center gap-2">
                <button
                  onClick={handlePrimaryAction}
                  disabled={
                    phase === "transcribing" ||
                    phase === "idle" ||
                    phase === "saving" ||
                    phase === "discarding"
                  }
                  data-testid="voice-primary"
                  aria-label={buttonLabel}
                  className="flex h-14 w-14 cursor-pointer items-center justify-center rounded-full bg-on-surface text-surface transition-opacity hover:opacity-90 disabled:cursor-not-allowed disabled:opacity-50"
                >
                  <span
                    className="material-symbols-outlined text-[24px] text-surface"
                    // Filled, at the app's icon weight (the icon font has
                    // no other weight).
                    style={{ fontVariationSettings: "'FILL' 1, 'wght' 200" }}
                    aria-hidden
                  >
                    {phase === "recording"
                      ? "stop"
                      : phase === "done"
                        ? "check"
                        : "settings_voice"}
                  </span>
                </button>
                <span className="ui-meta">{buttonLabel}</span>
              </div>
            )}
          </div>
        )}

        {/* Chat-mode review: editable transcript + Send / Re-record */}
        {mode === "chat" && phase === "reviewing" && (
          <div data-testid="voice-chat-review">
            <div className="px-4 py-4">
              <label className="block">
                <span className="ui-label mb-1.5 block">Message to send</span>
                <textarea
                  value={editingTranscript}
                  onChange={(e) => setEditingTranscript(e.target.value)}
                  onKeyDown={(e) => {
                    // Standard chat affordance: Enter sends, Shift+Enter newlines.
                    if (e.key === "Enter" && !e.shiftKey) {
                      e.preventDefault();
                      if (editingTranscript.trim()) sendChatTranscript();
                    }
                  }}
                  rows={3}
                  autoFocus
                  data-testid="voice-chat-transcript"
                  className="ui-input h-auto resize-none py-2"
                />
              </label>
              <p className="ui-meta mt-1.5">
                Enter to send · Shift + Enter for a new line
              </p>
            </div>
            <div className="flex justify-end gap-2 border-t border-outline-variant px-4 py-3">
              <button
                onClick={reRecord}
                data-testid="voice-chat-rerecord"
                className="ui-btn ui-btn-secondary"
              >
                Re-record
              </button>
              <button
                onClick={sendChatTranscript}
                disabled={!editingTranscript.trim()}
                data-testid="voice-chat-send"
                className="ui-btn ui-btn-primary"
              >
                Send
              </button>
            </div>
          </div>
        )}

        {/* Command-mode review with editable transaction fields */}
        {mode === "command" && phase === "reviewing" && parsed?.draft && draft && (
          <form
            data-testid="voice-review"
            onSubmit={(e) => {
              e.preventDefault();
              void saveEdits();
            }}
          >
            <div className="flex flex-col gap-4 px-4 py-4">
              <div className="flex items-center gap-2">
                <span className="ui-chip">
                  {draft.transaction_type === "income" ? "Income" : "Expense"}
                </span>
                <span className="ui-chip">{parsed?.currency || "USD"}</span>
              </div>

              <div className="grid grid-cols-2 gap-3">
                <Field label="Merchant">
                  <input
                    type="text"
                    value={draft.merchant_name}
                    onChange={(e) =>
                      setDraft({ ...draft, merchant_name: e.target.value })
                    }
                    data-testid="voice-edit-merchant"
                    className="ui-input"
                  />
                </Field>
                <Field label="Amount">
                  <input
                    type="number"
                    step="0.01"
                    min="0"
                    value={draft.amount}
                    onChange={(e) =>
                      setDraft({ ...draft, amount: e.target.value })
                    }
                    data-testid="voice-edit-amount"
                    className="ui-input ui-num"
                  />
                </Field>
              </div>
              <Field label="Type">
                <div className="flex gap-2">
                  {(["expense", "income"] as const).map((t) => (
                    <button
                      key={t}
                      type="button"
                      onClick={() => setDraft({ ...draft, transaction_type: t })}
                      data-testid={`voice-edit-type-${t}`}
                      aria-pressed={draft.transaction_type === t}
                      className={`ui-btn flex-1 capitalize ${
                        draft.transaction_type === t
                          ? "ui-btn-primary"
                          : "ui-btn-secondary text-on-surface-variant"
                      }`}
                    >
                      {t}
                    </button>
                  ))}
                </div>
              </Field>

              {/* Recurring controls — toggle is always shown so the user can
                  promote a one-off into a rule. When the parser already caught
                  a cadence ("every month") the toggle starts ON; otherwise
                  it's OFF with monthly defaults the user can adjust. */}
              {recurringDraft && (
                <div className="flex flex-col gap-4 border-t border-outline-variant pt-4">
                  <label className="flex cursor-pointer items-center justify-between gap-3">
                    <div>
                      <p className="text-[14px] font-medium text-on-surface">
                        Recurring
                      </p>
                      <p className="ui-meta">
                        Auto-create this transaction on a schedule.
                      </p>
                    </div>
                    <input
                      type="checkbox"
                      checked={recurringDraft.enabled}
                      onChange={(e) =>
                        setRecurringDraft({
                          ...recurringDraft,
                          enabled: e.target.checked,
                        })
                      }
                      data-testid="voice-edit-recurring-toggle"
                      className="h-4 w-4 cursor-pointer accent-on-surface"
                    />
                  </label>

                  {recurringDraft.enabled && (
                    <>
                      <div className="grid grid-cols-2 gap-3">
                        <Field label="Frequency">
                          <select
                            value={recurringDraft.frequency}
                            onChange={(e) =>
                              setRecurringDraft({
                                ...recurringDraft,
                                frequency: e.target.value as RecurrenceFrequency,
                              })
                            }
                            data-testid="voice-edit-frequency"
                            className="ui-input"
                          >
                            <option value="daily">Daily</option>
                            <option value="weekly">Weekly</option>
                            <option value="monthly">Monthly</option>
                            <option value="yearly">Yearly</option>
                          </select>
                        </Field>
                        <Field label="Every (interval)">
                          <input
                            type="number"
                            min={1}
                            max={365}
                            value={recurringDraft.interval}
                            onChange={(e) =>
                              setRecurringDraft({
                                ...recurringDraft,
                                interval: e.target.value,
                              })
                            }
                            data-testid="voice-edit-interval"
                            className="ui-input ui-num"
                          />
                        </Field>
                      </div>

                      <label className="flex cursor-pointer items-center justify-between gap-3">
                        <div>
                          <p className="text-[14px] font-medium text-on-surface">
                            Log today&apos;s first occurrence
                          </p>
                          <p className="ui-meta">
                            Off = skip the charge today; the rule still kicks in
                            next cycle.
                          </p>
                        </div>
                        <input
                          type="checkbox"
                          checked={recurringDraft.logFirst}
                          onChange={(e) =>
                            setRecurringDraft({
                              ...recurringDraft,
                              logFirst: e.target.checked,
                            })
                          }
                          data-testid="voice-edit-log-first"
                          className="h-4 w-4 cursor-pointer accent-on-surface"
                        />
                      </label>
                    </>
                  )}
                </div>
              )}

              {errorMsg && (
                <p data-testid="voice-error" className="text-[13px] text-error">
                  {errorMsg}
                </p>
              )}
            </div>

            <div className="flex flex-wrap items-center justify-end gap-2 border-t border-outline-variant px-4 py-3">
              <button
                type="button"
                onClick={() => void discard()}
                data-testid="voice-discard"
                className="ui-btn ui-btn-danger mr-auto"
              >
                Discard
              </button>
              <button
                type="button"
                onClick={reRecord}
                data-testid="voice-rerecord"
                className="ui-btn ui-btn-ghost"
              >
                Re-record
              </button>
              <button
                type="button"
                onClick={() => {
                  onTransactionCreated?.();
                  setPhase("done");
                }}
                data-testid="voice-confirm"
                className="ui-btn ui-btn-secondary"
              >
                Looks good
              </button>
              <button
                type="submit"
                data-testid="voice-save"
                className="ui-btn ui-btn-primary"
              >
                Save changes
              </button>
            </div>
          </form>
        )}
      </div>

      <style jsx>{`
        @keyframes waveform {
          0% { transform: scaleY(1); }
          100% { transform: scaleY(0.4); }
        }
      `}</style>
    </div>
  );
}

function Field({
  label,
  children,
}: {
  label: string;
  children: React.ReactNode;
}) {
  return (
    <label className="block">
      <span className="ui-label mb-1.5 block">{label}</span>
      {children}
    </label>
  );
}
