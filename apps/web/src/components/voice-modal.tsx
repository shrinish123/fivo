"use client";

import {
  ApiError,
  deleteRecurring,
  deleteTransaction,
  sendVoiceCommand,
  transcribeAudio,
  updateRecurring,
  updateTransaction,
  type RecurrenceFrequency,
  type RecurringResponse,
  type RecurringUpdate,
  type TransactionUpdate,
  type VoiceCommandResult,
} from "@fivo/api";
import { useCallback, useEffect, useRef, useState } from "react";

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
  result: VoiceCommandResult | null;
}

type Txn = Record<string, unknown> & {
  id: string;
  merchant_name: string;
  amount: number | string;
  transaction_type: string;
};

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
    result: null,
  });
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [draft, setDraft] = useState<{
    merchant_name: string;
    amount: string;
    transaction_type: "expense" | "income";
  } | null>(null);
  // Parallel draft state for the recurring rule when one was created.
  // `enabled=false` means the user toggled recurring off in the modal — on
  // save we'll demote the rule (delete it) and keep the one-off transaction.
  // `logFirst=false` means drop the materialized first-occurrence txn.
  const [recurringDraft, setRecurringDraft] = useState<{
    enabled: boolean;
    frequency: RecurrenceFrequency;
    interval: string;
    logFirst: boolean;
  } | null>(null);
  const recorderRef = useRef<MediaRecorder | null>(null);
  const chunksRef = useRef<Blob[]>([]);
  const streamRef = useRef<MediaStream | null>(null);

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
    setState({ transcript: "", result: null });
    setDraft(null);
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
            // Chat mode: just transcribe, hand back to caller. No transaction
            // creation, no review screen — the chat page handles the rest.
            const t = await transcribeAudio(blob);
            setState({
              transcript: t.transcript,
              result: null,
            });
            setEditingTranscript(t.transcript);
            setPhase("reviewing");
            return;
          }
          const result = await sendVoiceCommand(blob);
          setState({
            transcript: result.transcription.transcript,
            result,
          });
          if (result.recurring) {
            // Recurring path: show the same review form but with extra
            // toggles. The rule + first txn are already in the DB; save/
            // discard branches PATCH or DELETE based on what changed.
            const r = result.recurring;
            const t = (result.transaction ?? null) as Txn | null;
            setRecurringDraft({
              enabled: true,
              frequency: r.frequency as RecurrenceFrequency,
              interval: String(r.interval ?? 1),
              logFirst: t !== null,
            });
            setDraft({
              merchant_name: t
                ? String(t.merchant_name)
                : String(r.merchant_name),
              amount: t ? String(t.amount) : String(r.amount),
              transaction_type:
                ((t?.transaction_type ?? r.transaction_type) === "income"
                  ? "income"
                  : "expense") as "expense" | "income",
            });
            setPhase("reviewing");
            onTransactionCreated?.();
          } else if (result.transaction) {
            const t = result.transaction as Txn;
            setDraft({
              merchant_name: String(t.merchant_name),
              amount: String(t.amount),
              transaction_type: (t.transaction_type === "income"
                ? "income"
                : "expense") as "expense" | "income",
            });
            setPhase("reviewing");
            onTransactionCreated?.();
          } else {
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
      setState({ transcript: "", result: null });
      setDraft(null);
      setRecurringDraft(null);
      setEditingTranscript("");
      setErrorMsg(null);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open]);

  const reRecord = useCallback(() => {
    stopRecorder();
    setPhase("idle");
    setState({ transcript: "", result: null });
    setDraft(null);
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

  const result = state.result;
  const txn = result?.transaction as Txn | null;
  const recurring = (result as VoiceCommandResult | null)?.recurring ?? null;

  const saveEdits = useCallback(async () => {
    if (!draft) return;
    setPhase("saving");
    setErrorMsg(null);
    try {
      // ---- Recurring path ----
      if (recurring && recurringDraft) {
        const rule = recurring as RecurringResponse;
        const parsedAmt = Number(draft.amount);
        const parsedInterval = Math.max(
          1,
          Number.parseInt(recurringDraft.interval, 10) || 1,
        );

        // Patch the rule first (only fields that changed) — we always do
        // this even when the user toggles the rule off below, because the
        // PATCH is cheap and keeps the audit trail consistent.
        if (recurringDraft.enabled) {
          const patch: RecurringUpdate = {};
          if (draft.merchant_name !== rule.merchant_name) {
            patch.merchant_name = draft.merchant_name;
          }
          if (
            Number.isFinite(parsedAmt) &&
            parsedAmt > 0 &&
            parsedAmt !== Number(rule.amount)
          ) {
            patch.amount = parsedAmt;
          }
          if (draft.transaction_type !== String(rule.transaction_type)) {
            patch.transaction_type = draft.transaction_type;
          }
          if (recurringDraft.frequency !== rule.frequency) {
            patch.frequency = recurringDraft.frequency;
          }
          if (parsedInterval !== rule.interval) {
            patch.interval = parsedInterval;
          }
          if (Object.keys(patch).length > 0) {
            await updateRecurring(rule.id, patch);
          }
        } else {
          // User toggled recurring OFF — demote: delete the rule, the
          // first-occurrence transaction survives (FK is SET NULL).
          await deleteRecurring(rule.id);
        }

        // First-occurrence transaction handling
        if (txn) {
          if (!recurringDraft.logFirst) {
            // User toggled "log today" off → drop the materialized txn.
            await deleteTransaction(String(txn.id));
          } else {
            // Sync any merchant/amount/type edits down to the txn so the
            // dashboard shows what the user typed, not what the LLM heard.
            const patch: TransactionUpdate = {};
            if (draft.merchant_name !== String(txn.merchant_name)) {
              patch.merchant_name = draft.merchant_name;
            }
            if (
              Number.isFinite(parsedAmt) &&
              parsedAmt > 0 &&
              parsedAmt !== Number(txn.amount)
            ) {
              patch.amount = parsedAmt;
            }
            if (draft.transaction_type !== String(txn.transaction_type)) {
              patch.transaction_type = draft.transaction_type;
            }
            if (Object.keys(patch).length > 0) {
              await updateTransaction(String(txn.id), patch);
            }
          }
        }

        onTransactionCreated?.();
        setPhase("done");
        return;
      }

      // ---- Non-recurring path (existing behaviour) ----
      if (!txn) return;
      const patch: TransactionUpdate = {};
      if (draft.merchant_name !== String(txn.merchant_name)) {
        patch.merchant_name = draft.merchant_name;
      }
      const parsedAmt = Number(draft.amount);
      if (
        Number.isFinite(parsedAmt) &&
        parsedAmt > 0 &&
        parsedAmt !== Number(txn.amount)
      ) {
        patch.amount = parsedAmt;
      }
      if (draft.transaction_type !== String(txn.transaction_type)) {
        patch.transaction_type = draft.transaction_type;
      }
      if (Object.keys(patch).length > 0) {
        await updateTransaction(String(txn.id), patch);
        onTransactionCreated?.();
      }
      setPhase("done");
    } catch (err) {
      setPhase("reviewing");
      setErrorMsg(err instanceof ApiError ? err.message : "Couldn't save changes");
    }
  }, [draft, onTransactionCreated, recurring, recurringDraft, txn]);

  const discard = useCallback(async () => {
    setPhase("discarding");
    setErrorMsg(null);
    try {
      // Drop the rule first (FK was already set on the txn). Then drop the
      // materialized first transaction so balance + txn list reset.
      if (recurring) {
        try {
          await deleteRecurring((recurring as RecurringResponse).id);
        } catch {
          // already gone? keep going
        }
      }
      if (txn) {
        await deleteTransaction(String(txn.id));
      }
      onTransactionDiscarded?.();
      setPhase("done");
      setState({
        transcript: state.transcript,
        result: result
          ? { ...result, transaction: null, recurring: null }
          : null,
      });
    } catch (err) {
      setPhase("reviewing");
      setErrorMsg(err instanceof ApiError ? err.message : "Couldn't discard");
    }
  }, [onTransactionDiscarded, recurring, result, state.transcript, txn]);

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
                  ? "Recurring rule created"
                  : txn
                    ? "Transaction saved"
                    : result?.intent === "add_transaction"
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

  return (
    <div
      data-testid="voice-modal"
      className="fixed inset-0 z-[100] flex items-center justify-center p-10 bg-surface-container-lowest/90 backdrop-blur-md overflow-y-auto"
    >
      <div className="max-w-2xl w-full flex flex-col items-center">
        <button
          onClick={onClose}
          aria-label="Close voice modal"
          data-testid="voice-modal-close"
          className="absolute top-8 right-8 text-on-surface-variant/70 hover:text-on-surface transition-colors cursor-pointer z-10"
        >
          <span className="material-symbols-outlined text-2xl">close</span>
        </button>

        <div className="w-full flex flex-col items-center justify-center mb-8">
          <p
            data-testid="voice-headline"
            className="text-on-surface font-headline text-3xl font-extrabold tracking-tight mb-4"
          >
            {headline}
          </p>
          <p className="text-primary font-medium tracking-wide text-xs uppercase mb-8">
            Fivo Active
          </p>

          {(phase === "recording" || phase === "transcribing") && (
            <div className="flex items-center justify-center gap-2 h-20 mb-2">
              {[8, 12, 20, 14, 24, 16, 28, 12, 20, 10, 6].map((h, i) => (
                <div
                  key={i}
                  className="w-1 rounded-full bg-primary"
                  style={{
                    height: `${h * 4}px`,
                    animation:
                      phase === "recording"
                        ? `waveform ${0.8 + i * 0.1}s ease-in-out infinite alternate`
                        : undefined,
                    opacity: phase === "recording" ? 0.8 : 0.3,
                  }}
                />
              ))}
            </div>
          )}
        </div>

        {/* Transcript line — shown for command-mode results and outside the
            chat-mode editor (which has its own textarea). */}
        {state.transcript &&
          phase !== "recording" &&
          !(mode === "chat" && phase === "reviewing") && (
            <p
              data-testid="voice-transcript"
              className="font-body text-base text-on-surface/80 italic mb-6 text-center"
            >
              “{state.transcript}”
            </p>
          )}

        {/* Chat-mode review: editable transcript + Send / Re-record */}
        {mode === "chat" && phase === "reviewing" && (
          <div
            data-testid="voice-chat-review"
            className="w-full bg-surface-container rounded-2xl p-6 border border-outline-variant/40 mb-6"
          >
            <p className="text-[10px] uppercase font-bold tracking-widest text-on-surface-variant mb-3">
              Message to send
            </p>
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
              className="w-full bg-surface-container-high border border-outline-variant/50 rounded-lg px-4 py-3 text-on-surface focus:ring-2 focus:ring-primary/40 outline-none resize-none"
            />
            <p className="text-[10px] text-on-surface-variant/70 mt-1">
              Enter to send · Shift + Enter for a new line
            </p>
            <div className="flex gap-2 mt-4">
              <button
                onClick={sendChatTranscript}
                disabled={!editingTranscript.trim()}
                data-testid="voice-chat-send"
                className="flex-1 px-4 py-2.5 rounded-lg bg-primary text-on-primary text-xs font-bold uppercase tracking-widest hover:opacity-90 disabled:opacity-40 transition"
              >
                Send
              </button>
              <button
                onClick={reRecord}
                data-testid="voice-chat-rerecord"
                className="flex-1 px-4 py-2.5 rounded-lg bg-surface-container-high text-on-surface text-xs font-bold uppercase tracking-widest border border-outline-variant/50 hover:bg-surface-container-highest transition"
              >
                Re-record
              </button>
            </div>
          </div>
        )}

        {/* Command-mode review with editable transaction fields */}
        {mode === "command" && phase === "reviewing" && txn && draft && (
          <form
            data-testid="voice-review"
            onSubmit={(e) => {
              e.preventDefault();
              void saveEdits();
            }}
            className="w-full bg-surface-container rounded-2xl p-6 border border-outline-variant/40 mb-6"
          >
            <p className="text-[10px] uppercase font-bold tracking-widest text-on-surface-variant mb-4">
              {draft.transaction_type === "income" ? "Income" : "Expense"} ·{" "}
              {result?.currency || "USD"}
            </p>

            <div className="grid grid-cols-2 gap-4 mb-5">
              <Field label="Merchant">
                <input
                  type="text"
                  value={draft.merchant_name}
                  onChange={(e) =>
                    setDraft({ ...draft, merchant_name: e.target.value })
                  }
                  data-testid="voice-edit-merchant"
                  className="w-full bg-surface-container-high border border-outline-variant/50 rounded-lg px-3 py-2 text-on-surface focus:ring-2 focus:ring-primary/40 outline-none"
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
                  className="w-full bg-surface-container-high border border-outline-variant/50 rounded-lg px-3 py-2 text-on-surface tabular-nums focus:ring-2 focus:ring-primary/40 outline-none"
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
                    className={`flex-1 px-4 py-2 rounded-lg text-xs font-bold uppercase tracking-widest border transition ${
                      draft.transaction_type === t
                        ? "bg-primary text-on-primary border-primary"
                        : "bg-surface-container-high text-on-surface-variant border-outline-variant/50 hover:border-outline-variant/40"
                    }`}
                  >
                    {t}
                  </button>
                ))}
              </div>
            </Field>

            {/* Recurring controls — only shown when the voice command spelled
                out a cadence. Toggling "Recurring" off demotes the rule to a
                one-off (we delete the rule, the materialized txn survives). */}
            {recurring && recurringDraft && (
              <div className="mt-5 pt-5 border-t border-outline-variant/30 space-y-4">
                <label className="flex items-center justify-between gap-3 cursor-pointer">
                  <div>
                    <p className="text-xs font-bold uppercase tracking-widest text-on-surface">
                      Recurring
                    </p>
                    <p className="text-[11px] text-on-surface-variant">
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
                    className="w-5 h-5 accent-primary cursor-pointer"
                  />
                </label>

                {recurringDraft.enabled && (
                  <div className="grid grid-cols-2 gap-4">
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
                        className="w-full bg-surface-container-high border border-outline-variant/50 rounded-lg px-3 py-2 text-on-surface focus:ring-2 focus:ring-primary/40 outline-none"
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
                        className="w-full bg-surface-container-high border border-outline-variant/50 rounded-lg px-3 py-2 text-on-surface tabular-nums focus:ring-2 focus:ring-primary/40 outline-none"
                      />
                    </Field>
                  </div>
                )}

                <label className="flex items-center justify-between gap-3 cursor-pointer">
                  <div>
                    <p className="text-xs font-bold uppercase tracking-widest text-on-surface">
                      Log today's first occurrence
                    </p>
                    <p className="text-[11px] text-on-surface-variant">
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
                    className="w-5 h-5 accent-primary cursor-pointer"
                  />
                </label>
              </div>
            )}

            {errorMsg && (
              <p
                data-testid="voice-error"
                className="text-xs text-error mt-3"
              >
                {errorMsg}
              </p>
            )}

            <div className="flex flex-wrap gap-2 mt-6">
              <button
                type="submit"
                data-testid="voice-save"
                className="flex-1 min-w-[140px] px-4 py-2.5 rounded-lg bg-primary text-on-primary text-xs font-bold uppercase tracking-widest hover:opacity-90 transition"
              >
                Save changes
              </button>
              <button
                type="button"
                onClick={() => {
                  onTransactionCreated?.();
                  setPhase("done");
                }}
                data-testid="voice-confirm"
                className="flex-1 min-w-[140px] px-4 py-2.5 rounded-lg bg-surface-container-high text-on-surface text-xs font-bold uppercase tracking-widest border border-outline-variant/50 hover:bg-surface-container-highest transition"
              >
                Looks good
              </button>
              <button
                type="button"
                onClick={reRecord}
                data-testid="voice-rerecord"
                className="flex-1 min-w-[140px] px-4 py-2.5 rounded-lg bg-surface-container-high text-on-surface text-xs font-bold uppercase tracking-widest border border-outline-variant/50 hover:bg-surface-container-highest transition"
              >
                Re-record
              </button>
              <button
                type="button"
                onClick={() => void discard()}
                data-testid="voice-discard"
                className="flex-1 min-w-[140px] px-4 py-2.5 rounded-lg bg-error/10 text-error text-xs font-bold uppercase tracking-widest border border-error/30 hover:bg-error/20 transition"
              >
                Discard
              </button>
            </div>
          </form>
        )}

        {/* "Done" state */}
        {phase === "done" && !recurring && (
          <p className="text-on-surface-variant text-sm mb-6">
            {txn
              ? "All set. Your dashboard is updated."
              : result?.intent === "add_transaction"
                ? "Transaction discarded. You can start fresh whenever."
                : "Nothing to record — try saying 'spent 432 at Dominos'."}
          </p>
        )}

        {phase === "done" && recurring && (
          <p className="text-on-surface-variant text-sm mb-6 text-center">
            Recurring rule saved. Manage it any time from the Recurring page.
          </p>
        )}

        {/* When LLM didn't produce a transaction (intent unknown / error) */}
        {phase === "done" && !txn && result?.error && (
          <p
            data-testid="voice-error"
            className="text-sm text-error font-medium mb-6"
          >
            {result.error}
          </p>
        )}

        {phase === "error" && (
          <p
            data-testid="voice-error"
            className="text-sm text-error font-medium mb-6"
          >
            {errorMsg}
          </p>
        )}

        {/* Primary action button (mic / close) */}
        {phase !== "reviewing" && (
          <div className="relative group mt-4">
            <div className="absolute inset-0 rounded-full bg-primary/20 blur-2xl group-hover:bg-primary/30 transition-all duration-700" />
            <button
              onClick={handlePrimaryAction}
              disabled={
                phase === "transcribing" ||
                phase === "idle" ||
                phase === "saving" ||
                phase === "discarding"
              }
              data-testid="voice-primary"
              className="relative w-20 h-20 rounded-full bg-gradient-to-br from-primary to-primary-container flex items-center justify-center shadow-[0_24px_48px_rgba(107,216,203,0.3)] active:scale-[0.96] transition-transform duration-300 cursor-pointer disabled:opacity-50 disabled:cursor-not-allowed"
            >
              <span
                className="material-symbols-outlined text-on-primary-container text-3xl"
                style={{ fontVariationSettings: "'FILL' 1" }}
              >
                {phase === "recording"
                  ? "stop"
                  : phase === "done"
                    ? "check"
                    : "settings_voice"}
              </span>
            </button>
            <div className="absolute top-full mt-4 left-1/2 -translate-x-1/2 w-max">
              <span className="font-label text-[10px] font-bold tracking-[0.2em] text-primary uppercase">
                {buttonLabel}
              </span>
            </div>
          </div>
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
      <span className="text-[9px] uppercase font-bold tracking-widest text-on-surface-variant mb-1.5 block">
        {label}
      </span>
      {children}
    </label>
  );
}
