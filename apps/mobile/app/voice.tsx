import {
  ApiError,
  BASE_URL,
  createRecurring,
  deleteRecurring,
  deleteTransaction,
  getAccessToken,
  sendTextCommand,
  updateRecurring,
  updateTransaction,
  type RecurringResponse,
  type VoiceCommandResult,
} from "@fivo/api";
import { useRefreshStore } from "@fivo/store";
import {
  AudioModule,
  RecordingPresets,
  useAudioRecorder,
  type AudioRecorder,
} from "expo-audio";
import { File } from "expo-file-system";
import {
  cacheDirectory,
  deleteAsync,
  FileSystemUploadType,
  getInfoAsync,
  uploadAsync,
} from "expo-file-system/legacy";
import { useRouter } from "expo-router";
import { SymbolView } from "expo-symbols";
import {
  useEffect,
  useMemo,
  useRef,
  useState,
  type ComponentProps,
} from "react";
import {
  ActivityIndicator,
  Animated,
  Easing,
  Keyboard,
  Pressable,
  ScrollView,
  StyleSheet,
  Text,
  TextInput,
  View,
} from "react-native";
import { SafeAreaView } from "react-native-safe-area-context";

import { FormError } from "@/components/FormError";
import { pickReceiptFile, type PickedFile } from "@/lib/file-picker";
import { useKeyboardHeight } from "@/lib/keyboard";
import { radius, spacing, useTheme } from "@/lib/theme";
import type { ColorPalette, TextStyles } from "@/lib/theme";

type Phase =
  | "permission"
  | "ready"
  | "recording"
  | "uploading"
  | "done"
  | "discarding";

// Three ways to feed a command into the same downstream review flow.
// "file" is rendered in the UI as a disabled "Soon" pill so the
// segment looks intentional rather than half-built.
type InputMode = "voice" | "text" | "file";

interface ResultState {
  transcript: string;
  result: VoiceCommandResult;
}

// User-editable draft applied to the just-created server records via
// PATCH on Save. Frequency/interval/logFirstOccurrence only meaningful
// when isRecurring is true.
interface VoiceDraft {
  merchantName: string;
  amount: string; // input is text; coerced to number on save
  type: "expense" | "income";
  isRecurring: boolean;
  frequency: "daily" | "weekly" | "monthly" | "yearly";
  interval: string; // text → int on save
  logFirstOccurrence: boolean;
}

const FREQUENCIES: VoiceDraft["frequency"][] = [
  "daily",
  "weekly",
  "monthly",
  "yearly",
];

export default function VoiceModal() {
  const { colors, text } = useTheme();
  const styles = useMemo(() => makeStyles(colors, text), [colors, text]);
  const router = useRouter();
  const recorder = useAudioRecorder(RecordingPresets.HIGH_QUALITY);
  const [phase, setPhase] = useState<Phase>("ready");
  const [permissionDenied, setPermissionDenied] = useState(false);
  const [state, setState] = useState<ResultState | null>(null);
  const [draft, setDraft] = useState<VoiceDraft | null>(null);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  // Input mode for the command. Voice is default — text gives the user
  // a typed alternative for crowded rooms / accuracy-sensitive entries.
  // File is wired into the segment UI as disabled "Soon" for the next
  // iteration so the placement reads as intentional, not accidental.
  const [mode, setMode] = useState<InputMode>("voice");
  const [textInput, setTextInput] = useState("");
  const bumpRefresh = useRefreshStore((s) => s.bump);

  // Ask for mic permission on mount; start recording immediately if
  // granted AND we're in voice mode. In text mode we don't touch the
  // mic — sometimes the OS prompts for permission anyway depending on
  // platform, but at least we don't auto-start a recording the user
  // never asked for.
  useEffect(() => {
    if (mode !== "voice") return;
    (async () => {
      const permission = await AudioModule.requestRecordingPermissionsAsync();
      if (!permission.granted) {
        setPermissionDenied(true);
        setPhase("permission");
        return;
      }
      await startRecording(recorder, setPhase, setError);
    })();
    // Only run this once on mount. Mode-switching is handled in onModeChange.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // Switch input mode mid-modal. Voice → Text: cancel any recording so
  // we don't leave the mic hot in the background. Text → Voice: kick
  // off a fresh recording so the modal "just works" again.
  async function onModeChange(next: InputMode) {
    if (next === mode || phase === "uploading" || phase === "done" || saving)
      return;
    setError(null);
    if (mode === "voice" && phase === "recording") {
      // Best-effort stop; the next mode doesn't care about the bytes.
      try {
        await recorder.stop();
      } catch {
        /* ignore */
      }
    }
    setMode(next);
    if (next === "voice") {
      await startRecording(recorder, setPhase, setError);
    } else {
      setPhase("ready");
    }
  }

  // Text-mode submit. Skips the audio file plumbing entirely and POSTs
  // the text straight to the backend. Funnels into the same review
  // form as the voice path so the user experience after the parse is
  // identical.
  async function onSubmitText() {
    const text = textInput.trim();
    if (!text || phase === "uploading") return;
    Keyboard.dismiss();
    setError(null);
    setPhase("uploading");
    try {
      const result = await sendTextCommand(text);
      setState({
        transcript: result.transcription.transcript,
        result,
      });
      setDraft(buildDraft(result));
      if (result.transaction || result.recurring) {
        bumpRefresh();
      }
      setPhase("done");
    } catch (err) {
      const msg =
        err instanceof ApiError
          ? `${err.code}: ${err.message}`
          : err instanceof Error
            ? err.message
            : "Couldn't understand that. Try rephrasing.";
      setError(msg);
      setPhase("ready");
    }
  }

  // File-mode submit. Picks a file (image or PDF), uploads it via the
  // multipart endpoint, funnels into the same review pipeline.
  async function onSubmitFile(file: PickedFile) {
    if (phase === "uploading") return;
    Keyboard.dismiss();
    setError(null);
    setPhase("uploading");
    try {
      const result = await uploadFileCommand(file);
      setState({
        transcript: result.transcription.transcript,
        result,
      });
      setDraft(buildDraft(result));
      if (result.transaction || result.recurring) {
        bumpRefresh();
      }
      setPhase("done");
    } catch (err) {
      const msg =
        err instanceof ApiError
          ? `${err.code}: ${err.message}`
          : err instanceof Error
            ? err.message
            : "Couldn't process this file. Try again.";
      setError(msg);
      setPhase("ready");
    }
  }

  async function onStop() {
    if (phase !== "recording") return;
    try {
      setPhase("uploading");
      await recorder.stop();
      // Android's MediaRecorder writes asynchronously — stop() resolves
      // before the final encoded frames hit disk. Poll for a non-empty
      // file (up to ~1s) before continuing; this is what makes the
      // difference between a 0-byte upload and the real audio.
      const uri = recorder.uri;
      if (!uri) {
        setPhase("ready");
        setError("Nothing was recorded. Try again.");
        return;
      }
      const finalUri = await waitForRecordingBytes(uri);
      console.log("[voice] uploading", { uri: finalUri });
      const result = await uploadVoiceCommand(finalUri);
      setState({
        transcript: result.transcription.transcript,
        result,
      });
      setDraft(buildDraft(result));
      // Notify the rest of the app to re-fetch. Any screen whose effect
      // deps include the refresh tick will pull fresh server data the next
      // time it renders — so when the user dismisses this modal, Home,
      // Activity, Analytics, etc. already reflect the new transaction.
      if (result.transaction || result.recurring) {
        bumpRefresh();
      }
      setPhase("done");
    } catch (err) {
      console.error("[voice] upload failed", err);
      // Surface the real error string. Without this we collapsed every
      // error into "Voice command failed" which made debugging impossible.
      const msg =
        err instanceof ApiError
          ? `${err.code}: ${err.message}`
          : err instanceof Error
            ? err.message
            : "Voice command failed";
      setError(msg);
      setPhase("ready");
    }
  }

  async function onDiscard() {
    if (!state) {
      close();
      return;
    }
    setPhase("discarding");
    try {
      await rollbackResult(state.result);
    } catch {
      // soft-fail; user can manually delete later if needed
    }
    bumpRefresh();
    close();
  }

  // Apply any user edits in the draft on top of the server-created records.
  // Server already created the rows from the AI parse — Save just PATCHes
  // them into the user's preferred shape. If they demoted recurring → one-off
  // we delete the recurring row but keep the first txn.
  async function onSaveChanges() {
    if (!state || !draft) {
      close();
      return;
    }
    Keyboard.dismiss();
    setSaving(true);
    setError(null);
    try {
      const txnRaw = state.result.transaction as
        | { id?: string }
        | null
        | undefined;
      const recurring = state.result.recurring;

      const amountNum = Number(draft.amount);
      if (!draft.merchantName.trim() || !(amountNum > 0)) {
        setError("Merchant and a positive amount are required.");
        setSaving(false);
        return;
      }

      // The recurring rule and its first-occurrence transaction share
      // merchant + amount + type, so push the same patch to both when
      // both exist.
      const txnPatch = {
        merchant_name: draft.merchantName.trim(),
        amount: amountNum,
        transaction_type: draft.type,
      } as const;

      if (txnRaw?.id) {
        await updateTransaction(txnRaw.id, txnPatch);
      }

      if (recurring) {
        if (!draft.isRecurring) {
          // Demote to one-off: delete the rule, leave first txn.
          await deleteRecurring(recurring.id);
        } else {
          const intervalNum = parseInt(draft.interval, 10);
          await updateRecurring(recurring.id, {
            merchant_name: draft.merchantName.trim(),
            amount: amountNum,
            transaction_type: draft.type,
            frequency: draft.frequency,
            interval:
              Number.isFinite(intervalNum) && intervalNum > 0
                ? intervalNum
                : 1,
          });
        }
      } else if (draft.isRecurring) {
        // Voice didn't detect a cadence but the user flipped the toggle on
        // post-hoc. Create the rule now. log_first_occurrence is false
        // because the existing one-off txn IS the first occurrence — we
        // don't want the backend to generate a duplicate.
        const intervalNum = parseInt(draft.interval, 10);
        await createRecurring({
          merchant_name: draft.merchantName.trim(),
          amount: amountNum,
          transaction_type: draft.type,
          payment_method: "card",
          frequency: draft.frequency,
          interval:
            Number.isFinite(intervalNum) && intervalNum > 0
              ? intervalNum
              : 1,
          log_first_occurrence: false,
        });
      }

      bumpRefresh();
      close();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Couldn't save changes");
    } finally {
      setSaving(false);
    }
  }

  // "Re-record" — wipe whatever the server saved so we don't leave orphan
  // rows behind, then drop back to a fresh recording state.
  async function onReRecord() {
    if (state) {
      try {
        await rollbackResult(state.result);
        bumpRefresh();
      } catch {
        // best-effort cleanup; carry on with re-record
      }
    }
    setState(null);
    setDraft(null);
    setError(null);
    await startRecording(recorder, setPhase, setError);
  }

  function close() {
    router.back();
  }

  const kbHeight = useKeyboardHeight();

  return (
    // paddingBottom lifts the whole backdrop above the keyboard. The
    // sheet sits at the bottom of the backdrop's content rect, so it
    // rides up with the keyboard automatically.
    <View style={[styles.backdrop, { paddingBottom: kbHeight }]}>
      <Pressable style={styles.dismissArea} onPress={close} />
      <SafeAreaView
        // When the keyboard is up, suppress the bottom safe-area inset
        // — the keyboard's height already includes the home-indicator
        // area, so adding the inset on top of it would double-count.
        edges={kbHeight > 0 ? [] : ["bottom"]}
        style={styles.sheet}
      >
        <View style={styles.handle} />
        <Pressable
          onPress={close}
          hitSlop={10}
          style={styles.closeButton}
          accessibilityLabel="Close voice modal"
        >
          <SymbolView
            name={{ ios: "xmark", android: "close", web: "close" }}
            tintColor={colors.onSurfaceVariant}
            size={20}
          />
        </Pressable>

        <Text style={styles.heading}>
          {phase === "recording"
            ? "Listening…"
            : phase === "uploading"
              ? "Understanding…"
              : phase === "discarding"
                ? "Discarding…"
                : phase === "done"
                  ? state?.result.recurring
                    ? "Review recurring rule"
                    : state?.result.transaction
                      ? "Review transaction"
                      : "Got it"
                  : permissionDenied
                    ? "Microphone needed"
                    : mode === "text"
                      ? "Type your command"
                      : "Ready"}
        </Text>
        <Text style={styles.subheading}>Fivo Active</Text>

        {/* Mode segment — hide once the user has a result on screen so
            the review form stays the focus. */}
        {phase !== "done" && phase !== "uploading" && phase !== "discarding" ? (
          <ModeSegment mode={mode} onChange={onModeChange} />
        ) : null}

        {phase === "recording" ? <Waveform active /> : null}
        {phase === "uploading" ? (
          <ActivityIndicator color={colors.primary} style={{ marginTop: 40 }} />
        ) : null}

        {state && draft ? (
          <ReviewForm
            state={state}
            draft={draft}
            setDraft={setDraft}
          />
        ) : phase === "permission" ? (
          <Text style={styles.permissionText}>
            Mic access was denied. Enable it in your phone's Settings → Apps →
            Fivo → Permissions, then reopen this sheet.
          </Text>
        ) : null}

        <FormError message={error} />

        {/* Per-mode input affordance. Only shown when no result yet —
            the review form takes over once phase === "done". */}
        {phase !== "done" && phase !== "uploading" && phase !== "discarding" ? (
          mode === "voice" ? (
            phase === "recording" ? (
              <MicButton
                onPress={onStop}
                icon="stop.fill"
                label="Tap to finish"
              />
            ) : null
          ) : mode === "text" ? (
            <TextEntry
              value={textInput}
              onChange={setTextInput}
              onSubmit={onSubmitText}
            />
          ) : mode === "file" ? (
            <FileEntry
              onPick={async () => {
                setError(null);
                try {
                  const picked = await pickReceiptFile();
                  if (picked) await onSubmitFile(picked);
                } catch (err) {
                  setError(
                    err instanceof Error ? err.message : "Couldn't open file picker",
                  );
                }
              }}
            />
          ) : null
        ) : null}

        {phase === "done" ? (
          <View style={styles.actionsCol}>
            <Pressable
              onPress={onSaveChanges}
              disabled={saving}
              style={({ pressed }) => [
                styles.actionPrimary,
                saving && { opacity: 0.5 },
                pressed && { opacity: 0.7 },
              ]}
            >
              {saving ? (
                <ActivityIndicator color={colors.onPrimary} size="small" />
              ) : (
                <Text style={styles.actionPrimaryText}>Save changes</Text>
              )}
            </Pressable>
            <View style={styles.actionsRow}>
              <Pressable
                onPress={onReRecord}
                disabled={saving}
                style={({ pressed }) => [
                  styles.actionGhost,
                  saving && { opacity: 0.4 },
                  pressed && { opacity: 0.6 },
                ]}
              >
                <SymbolView
                  name={{ ios: "mic", android: "mic", web: "mic" }}
                  tintColor={colors.onSurfaceVariant}
                  size={14}
                />
                <Text style={styles.actionGhostText}>Re-record</Text>
              </Pressable>
              <Pressable
                onPress={onDiscard}
                disabled={saving}
                style={({ pressed }) => [
                  styles.actionSecondary,
                  saving && { opacity: 0.4 },
                  pressed && { opacity: 0.6 },
                ]}
              >
                <Text style={styles.actionSecondaryText}>Discard</Text>
              </Pressable>
            </View>
          </View>
        ) : null}
      </SafeAreaView>
    </View>
  );
}

// -- audio helpers -----------------------------------------------------------

/**
 * Polls the recording file until it shows non-zero bytes. Android's
 * MediaRecorder finalizes the encoded file asynchronously after stop()
 * — reading the URI immediately gives you a 0-byte placeholder. Most
 * of the time the file is ready within 100-300ms; we give it up to 1s
 * before giving up.
 */
async function waitForRecordingBytes(uri: string): Promise<string> {
  const attempts = 10;
  for (let i = 0; i < attempts; i++) {
    const info = await getInfoAsync(uri);
    if (info.exists && info.size > 0) {
      console.log("[voice] source ready after", i * 100, "ms, size=", info.size);
      return uri;
    }
    await new Promise((r) => setTimeout(r, 100));
  }
  // Last check: if it's still 0 bytes the encoder didn't write anything
  // useful. Throw so the user sees the empty-recording error and we
  // don't ship a useless multipart to Groq.
  const info = await getInfoAsync(uri);
  if (!info.exists) throw new Error("Recording file vanished.");
  if (info.size === 0) {
    throw new Error("Recording was empty (0 bytes) after waiting 1s.");
  }
  return uri;
}

async function safeDelete(uri: string): Promise<void> {
  try {
    await deleteAsync(uri, { idempotent: true });
  } catch {
    // Best-effort cleanup; never let it block the user flow.
  }
}

async function startRecording(
  recorder: AudioRecorder,
  setPhase: (p: Phase) => void,
  setError: (e: string | null) => void,
) {
  try {
    await recorder.prepareToRecordAsync();
    recorder.record();
    setPhase("recording");
  } catch (err) {
    setError(
      err instanceof Error ? err.message : "Could not start microphone.",
    );
    setPhase("ready");
  }
}

async function uploadVoiceCommand(uri: string): Promise<VoiceCommandResult> {
  // In Expo Go, expo-audio writes the recording to its own private cache
  // (/data/user/0/host.exp.exponent/cache/Audio/...). Expo-file-system's
  // native uploader can't open that path cross-module and bails with
  // "isn't readable". Fix: copy the file into our own cache dir first
  // (a path expo-file-system DOES have access to), then upload from
  // there. Clean up after either outcome.
  const token = getAccessToken();
  const url = `${BASE_URL}/voice/command`;

  if (!cacheDirectory) {
    throw new Error("FileSystem.cacheDirectory unavailable on this platform.");
  }
  const stableUri = `${cacheDirectory}voice-${Date.now()}.m4a`;

  // File.copy() in SDK 56 returns a Promise. Without awaiting it, the
  // call returns immediately and the destination file doesn't exist yet
  // when we read it back. Awaiting fixes the "0 bytes" / "exists=false"
  // ghost. (This worked at all on dev builds because Expo Go's sandbox
  // permission check was the dominant failure; once that's gone, the
  // async-not-awaited bug surfaced.)
  try {
    const src = new File(uri);
    const dst = new File(stableUri);
    await src.copy(dst);
  } catch (err) {
    throw new Error(
      `Couldn't stage recording for upload. ` +
        `(${err instanceof Error ? err.message : "copy error"})`,
    );
  }

  // Verify the copy actually has bytes — silent zero-byte files are
  // common when stop() returns before the encoder flushes.
  // size is returned automatically when the file exists; no option needed.
  const info = await getInfoAsync(stableUri);
  console.log(
    "[voice] copied to",
    stableUri,
    "size=",
    info.exists ? info.size : "(missing)",
    "exists=",
    info.exists,
  );
  if (!info.exists || info.size === 0) {
    await safeDelete(stableUri);
    throw new Error("Recording was empty (0 bytes). Try again.");
  }

  console.log("[voice] uploadAsync", url, "tokenLen=", token?.length ?? 0);

  let result;
  try {
    result = await uploadAsync(url, stableUri, {
      httpMethod: "POST",
      uploadType: FileSystemUploadType.MULTIPART,
      fieldName: "audio",
      mimeType: "audio/m4a",
      parameters: {},
      headers: token ? { Authorization: `Bearer ${token}` } : undefined,
    });
  } catch (networkErr) {
    await safeDelete(stableUri);
    throw new Error(
      `Couldn't reach ${url}. Phone on same Wi-Fi as Mac? IP changed? ` +
        `(${networkErr instanceof Error ? networkErr.message : "network error"})`,
    );
  }
  // Drop the temp file once we have a response (success OR error — the
  // body's been read either way, no point keeping the audio around).
  await safeDelete(stableUri);

  let parsed: unknown = null;
  try {
    parsed = result.body ? JSON.parse(result.body) : null;
  } catch {
    throw new Error(
      `Server returned ${result.status} with non-JSON body: ${result.body.slice(0, 200)}`,
    );
  }
  const json = parsed as VoiceCommandResult & {
    detail?: { code?: string; message?: string };
  } | null;

  if (result.status < 200 || result.status >= 300) {
    const detail = json?.detail;
    if (detail && typeof detail === "object") {
      throw new ApiError(
        result.status,
        detail.code ?? "ERROR",
        detail.message ?? "Voice command failed",
      );
    }
    throw new ApiError(
      result.status,
      "ERROR",
      `Voice command failed (HTTP ${result.status})`,
    );
  }
  return json as VoiceCommandResult;
}

async function uploadFileCommand(file: PickedFile): Promise<VoiceCommandResult> {
  // Receipt / bill upload. Same multipart shape as voice but the field
  // is "file" (matches the backend `UploadFile = File(...)` param name)
  // and the URL is the new /command/file endpoint.
  //
  // Unlike voice, we don't need to stage-copy: the file-picker wrapper
  // already copied the selection into our cache dir, so the URI passed
  // in is one we can read from cross-module.
  const token = getAccessToken();
  const url = `${BASE_URL}/voice/command/file`;

  // Sanity-check size before we ship it across the LAN. Matches the
  // backend's MAX_FILE_BYTES so the user gets a clean local error
  // instead of waiting for the server to reject.
  if (file.size != null && file.size > 15 * 1024 * 1024) {
    throw new Error("File exceeds 15 MB limit. Crop or resize the photo.");
  }

  let result;
  try {
    result = await uploadAsync(url, file.uri, {
      httpMethod: "POST",
      uploadType: FileSystemUploadType.MULTIPART,
      fieldName: "file",
      mimeType: file.mimeType,
      parameters: {},
      headers: token ? { Authorization: `Bearer ${token}` } : undefined,
    });
  } catch (networkErr) {
    throw new Error(
      `Couldn't reach ${url}. ` +
        `(${networkErr instanceof Error ? networkErr.message : "network error"})`,
    );
  }

  let parsed: unknown = null;
  try {
    parsed = result.body ? JSON.parse(result.body) : null;
  } catch {
    throw new Error(
      `Server returned ${result.status} with non-JSON body: ${result.body.slice(0, 200)}`,
    );
  }
  const json = parsed as
    | (VoiceCommandResult & {
        detail?: { code?: string; message?: string };
      })
    | null;

  if (result.status < 200 || result.status >= 300) {
    const detail = json?.detail;
    if (detail && typeof detail === "object") {
      throw new ApiError(
        result.status,
        detail.code ?? "ERROR",
        detail.message ?? "File command failed",
      );
    }
    throw new ApiError(
      result.status,
      "ERROR",
      `File command failed (HTTP ${result.status})`,
    );
  }
  return json as VoiceCommandResult;
}

// -- pieces ------------------------------------------------------------------

// Mode selector: three-up segment that swaps the input UI in the modal.
// "file" is rendered but disabled (`Soon`) so the placement reads as
// intentional rather than half-built; tapping it does nothing.
function ModeSegment({
  mode,
  onChange,
}: {
  mode: InputMode;
  onChange: (next: InputMode) => void;
}) {
  const { colors } = useTheme();
  const styles = useMemo(() => makeModeSegmentStyles(colors), [colors]);
  const items: {
    id: InputMode;
    icon: ComponentProps<typeof SymbolView>["name"];
    label: string;
    disabled?: boolean;
  }[] = [
    {
      id: "voice",
      icon: { ios: "mic", android: "mic", web: "mic" },
      label: "Voice",
    },
    {
      id: "text",
      icon: {
        ios: "keyboard",
        android: "keyboard",
        web: "keyboard",
      },
      label: "Text",
    },
    {
      id: "file",
      icon: {
        ios: "paperclip",
        android: "attach_file",
        web: "attach_file",
      },
      label: "File",
    },
  ];
  return (
    <View style={styles.wrap}>
      {items.map((it) => {
        const active = mode === it.id;
        return (
          <Pressable
            key={it.id}
            onPress={() => !it.disabled && onChange(it.id)}
            disabled={it.disabled}
            style={({ pressed }) => [
              styles.btn,
              active && styles.btnActive,
              it.disabled && { opacity: 0.4 },
              pressed && !it.disabled && { opacity: 0.7 },
            ]}
            accessibilityRole="button"
            accessibilityLabel={`${it.label} input`}
            accessibilityState={{ selected: active, disabled: it.disabled }}
          >
            <SymbolView
              name={it.icon}
              tintColor={active ? colors.onPrimary : colors.onSurfaceVariant}
              size={16}
            />
            <Text
              style={[
                styles.btnText,
                active && { color: colors.onPrimary },
              ]}
            >
              {it.label}
            </Text>
            {it.disabled ? <Text style={styles.soonPill}>SOON</Text> : null}
          </Pressable>
        );
      })}
    </View>
  );
}

function makeModeSegmentStyles(colors: ColorPalette) {
  return StyleSheet.create({
    wrap: {
      flexDirection: "row",
      gap: 4,
      backgroundColor: colors.surfaceContainerHigh,
      padding: 4,
      borderRadius: radius.pill,
      alignSelf: "center",
      marginTop: spacing.lg,
    },
    btn: {
      flexDirection: "row",
      alignItems: "center",
      gap: 6,
      paddingHorizontal: spacing.md,
      paddingVertical: 8,
      borderRadius: radius.pill,
    },
    btnActive: { backgroundColor: colors.primary },
    btnText: {
      color: colors.onSurfaceVariant,
      fontSize: 12,
      fontWeight: "700",
      letterSpacing: 0.4,
    },
    soonPill: {
      marginLeft: 4,
      color: colors.onSurfaceVariant,
      fontSize: 8,
      fontWeight: "800",
      letterSpacing: 1.2,
      backgroundColor: colors.surfaceContainerLow,
      paddingHorizontal: 4,
      paddingVertical: 1,
      borderRadius: 4,
    },
  });
}

// Multi-line text command entry used when mode === "text". Send button
// is a circular icon that mirrors the assistant chat's send affordance
// so users get a consistent muscle-memory across the two surfaces.
function TextEntry({
  value,
  onChange,
  onSubmit,
  disabled,
}: {
  value: string;
  onChange: (next: string) => void;
  onSubmit: () => void;
  disabled?: boolean;
}) {
  const { colors } = useTheme();
  const styles = useMemo(() => makeTextEntryStyles(colors), [colors]);
  const canSend = !disabled && value.trim().length > 0;
  return (
    <View style={styles.wrap}>
      <TextInput
        value={value}
        onChangeText={onChange}
        placeholder="e.g. 200 on coffee · monthly 1500 rent"
        placeholderTextColor={colors.outline}
        style={styles.input}
        multiline
        autoFocus
        editable={!disabled}
        maxLength={4000}
        textAlignVertical="top"
        returnKeyType="send"
        onSubmitEditing={() => canSend && onSubmit()}
      />
      <Pressable
        onPress={onSubmit}
        disabled={!canSend}
        style={({ pressed }) => [
          styles.sendBtn,
          !canSend && { opacity: 0.4 },
          pressed && canSend && { opacity: 0.8 },
        ]}
        accessibilityRole="button"
        accessibilityLabel="Send command"
      >
        <SymbolView
          name={{
            ios: "arrow.up",
            android: "arrow_upward",
            web: "arrow_upward",
          }}
          tintColor={colors.onPrimary}
          size={18}
        />
      </Pressable>
    </View>
  );
}

function makeTextEntryStyles(colors: ColorPalette) {
  return StyleSheet.create({
    wrap: {
      flexDirection: "row",
      alignItems: "flex-end",
      gap: spacing.sm,
      marginTop: spacing.xxl,
    },
    input: {
      flex: 1,
      minHeight: 56,
      maxHeight: 140,
      backgroundColor: colors.surfaceContainerHigh,
      borderRadius: radius.lg,
      paddingHorizontal: spacing.md,
      paddingVertical: 12,
      color: colors.onSurface,
      fontSize: 15,
    },
    sendBtn: {
      width: 48,
      height: 48,
      borderRadius: radius.pill,
      backgroundColor: colors.primary,
      alignItems: "center",
      justifyContent: "center",
    },
  });
}

// Receipt / bill picker for file mode. Pressing "Pick a file" opens the
// system picker; on selection the upload + review flow is handled by
// the parent (so the busy/error state lives next to the rest of the
// modal's phase machinery rather than being duplicated here).
function FileEntry({ onPick }: { onPick: () => Promise<void> }) {
  const { colors } = useTheme();
  const styles = useMemo(() => makeFileEntryStyles(colors), [colors]);
  return (
    <View style={styles.wrap}>
      <View style={styles.iconWrap}>
        <SymbolView
          name={{
            ios: "doc.text.image",
            android: "receipt_long",
            web: "receipt_long",
          }}
          tintColor={colors.primary}
          size={40}
        />
      </View>
      <Text style={styles.title}>Pick a receipt or bill</Text>
      <Text style={styles.subtitle}>
        Photo, PDF, or screenshot — we'll extract the merchant, amount,
        and date for you to review.
      </Text>
      <Pressable
        onPress={onPick}
        style={({ pressed }) => [
          styles.pickBtn,
          pressed && { opacity: 0.8 },
        ]}
        accessibilityRole="button"
        accessibilityLabel="Pick a file"
      >
        <SymbolView
          name={{
            ios: "paperclip",
            android: "attach_file",
            web: "attach_file",
          }}
          tintColor={colors.onPrimary}
          size={16}
        />
        <Text style={styles.pickBtnText}>Pick a file</Text>
      </Pressable>
    </View>
  );
}

function makeFileEntryStyles(colors: ColorPalette) {
  return StyleSheet.create({
    wrap: {
      alignItems: "center",
      gap: spacing.sm,
      marginTop: spacing.xxl,
      paddingHorizontal: spacing.lg,
    },
    iconWrap: {
      width: 72,
      height: 72,
      borderRadius: radius.pill,
      backgroundColor: colors.primary + "1F",
      alignItems: "center",
      justifyContent: "center",
      marginBottom: spacing.sm,
    },
    title: {
      fontSize: 16,
      fontWeight: "800",
      color: colors.onSurface,
    },
    subtitle: {
      fontSize: 12,
      color: colors.onSurfaceVariant,
      textAlign: "center",
      lineHeight: 17,
      maxWidth: 280,
      marginBottom: spacing.md,
    },
    pickBtn: {
      flexDirection: "row",
      alignItems: "center",
      gap: 8,
      backgroundColor: colors.primary,
      paddingHorizontal: spacing.xl,
      paddingVertical: 12,
      borderRadius: radius.pill,
    },
    pickBtnText: {
      color: colors.onPrimary,
      fontSize: 13,
      fontWeight: "800",
      letterSpacing: 0.6,
      textTransform: "uppercase",
    },
  });
}

function MicButton({
  onPress,
  icon,
  label,
}: {
  onPress: () => void;
  icon: string;
  label: string;
}) {
  const { colors, text } = useTheme();
  const styles = useMemo(() => makeStyles(colors, text), [colors, text]);
  return (
    <View style={{ alignItems: "center", marginTop: 28 }}>
      <Pressable
        onPress={onPress}
        style={({ pressed }) => [
          styles.micButton,
          pressed && { transform: [{ scale: 0.94 }] },
        ]}
      >
        <SymbolView
          name={
            {
              ios: icon as never,
              android: icon === "stop.fill" ? "stop" : "mic",
              web: icon === "stop.fill" ? "stop" : "mic",
            } as never
          }
          tintColor={colors.onPrimary}
          size={32}
        />
      </Pressable>
      <Text style={styles.micLabel}>{label}</Text>
    </View>
  );
}

function Waveform({ active }: { active: boolean }) {
  const { colors, text } = useTheme();
  const styles = useMemo(() => makeStyles(colors, text), [colors, text]);
  // Eight bars with staggered scale animation. Visual only — not tied to
  // the actual audio amplitude; that's a polish iteration for later.
  const anims = useRef(
    Array.from({ length: 8 }).map(() => new Animated.Value(0.3)),
  ).current;

  useEffect(() => {
    if (!active) return;
    const loops = anims.map((v, i) =>
      Animated.loop(
        Animated.sequence([
          Animated.timing(v, {
            toValue: 1,
            duration: 500 + i * 50,
            delay: i * 60,
            easing: Easing.inOut(Easing.quad),
            useNativeDriver: true,
          }),
          Animated.timing(v, {
            toValue: 0.3,
            duration: 500 + i * 50,
            easing: Easing.inOut(Easing.quad),
            useNativeDriver: true,
          }),
        ]),
      ),
    );
    loops.forEach((l) => l.start());
    return () => loops.forEach((l) => l.stop());
  }, [active, anims]);

  return (
    <View style={styles.waveform}>
      {anims.map((v, i) => (
        <Animated.View
          key={i}
          style={[
            styles.waveformBar,
            {
              transform: [{ scaleY: v }],
            },
          ]}
        />
      ))}
    </View>
  );
}

function buildDraft(result: VoiceCommandResult): VoiceDraft {
  // Result shapes: a transaction-only result has `transaction` set; a
  // cadence-detected result has both `transaction` (first occurrence) AND
  // `recurring`. We prefer the recurring row's fields for the shared
  // pieces because they're typed (RecurringResponse) vs the loose
  // Record<string, unknown> on transaction.
  const txn = result.transaction as
    | {
        merchant_name?: string;
        amount?: number | string;
        transaction_type?: string;
      }
    | null
    | undefined;
  const r = result.recurring;
  const merchant = r?.merchant_name ?? txn?.merchant_name ?? "";
  const amount = String(r?.amount ?? txn?.amount ?? "0");
  const type =
    (r?.transaction_type as "expense" | "income" | undefined) ??
    (txn?.transaction_type as "expense" | "income" | undefined) ??
    "expense";
  return {
    merchantName: merchant,
    amount,
    type,
    isRecurring: !!r,
    frequency:
      (r?.frequency as VoiceDraft["frequency"] | undefined) ?? "monthly",
    interval: String(r?.interval ?? 1),
    logFirstOccurrence: true,
  };
}

// Undo the server-side records this voice command produced. Used for
// both Discard and Re-record.
async function rollbackResult(result: VoiceCommandResult): Promise<void> {
  const txn = result.transaction as { id?: string } | null | undefined;
  const recurring = result.recurring;
  // Delete recurring first so the cascade doesn't double-delete the
  // first-occurrence transaction.
  if (recurring?.id) {
    await deleteRecurring(recurring.id).catch(() => {});
  }
  if (txn?.id) {
    await deleteTransaction(txn.id).catch(() => {});
  }
}

interface ReviewFormProps {
  state: ResultState;
  draft: VoiceDraft;
  setDraft: (d: VoiceDraft) => void;
}

function ReviewForm({ state, draft, setDraft }: ReviewFormProps) {
  const { colors, text } = useTheme();
  const styles = useMemo(() => makeStyles(colors, text), [colors, text]);
  const [freqOpen, setFreqOpen] = useState(false);

  if (state.result.error && !state.result.transaction && !state.result.recurring) {
    return (
      <View style={styles.resultWrap}>
        {state.transcript ? (
          <Text style={styles.transcript}>"{state.transcript}"</Text>
        ) : null}
        <Text style={styles.errorInline}>{state.result.error}</Text>
      </View>
    );
  }

  return (
    <ScrollView
      style={styles.formScroll}
      contentContainerStyle={styles.formScrollContent}
      keyboardShouldPersistTaps="handled"
    >
      {state.transcript ? (
        <Text style={styles.transcript}>"{state.transcript}"</Text>
      ) : null}

      <View style={styles.formField}>
        <Text style={text.label}>Type</Text>
        <View style={styles.segment}>
          {(["expense", "income"] as const).map((t) => {
            const active = draft.type === t;
            return (
              <Pressable
                key={t}
                onPress={() => setDraft({ ...draft, type: t })}
                style={[
                  styles.segmentBtn,
                  active && styles.segmentBtnActive,
                ]}
              >
                <Text
                  style={[
                    styles.segmentText,
                    active && styles.segmentTextActive,
                  ]}
                >
                  {t === "expense" ? "Expense" : "Income"}
                </Text>
              </Pressable>
            );
          })}
        </View>
      </View>

      <View style={styles.formField}>
        <Text style={text.label}>Merchant</Text>
        <TextInput
          value={draft.merchantName}
          onChangeText={(v) => setDraft({ ...draft, merchantName: v })}
          style={styles.formInput}
          placeholderTextColor={colors.outline}
          maxLength={200}
        />
      </View>

      <View style={styles.formField}>
        <Text style={text.label}>
          Amount · {state.result.currency || "USD"}
        </Text>
        <TextInput
          value={draft.amount}
          onChangeText={(v) => setDraft({ ...draft, amount: v })}
          style={styles.formInput}
          keyboardType="decimal-pad"
          placeholderTextColor={colors.outline}
        />
      </View>

      <Pressable
            onPress={() =>
              setDraft({ ...draft, isRecurring: !draft.isRecurring })
            }
            style={styles.toggleRowVoice}
          >
            <View
              style={[
                styles.checkboxVoice,
                draft.isRecurring && styles.checkboxVoiceOn,
              ]}
            >
              {draft.isRecurring ? (
                <Text style={styles.checkMarkVoice}>✓</Text>
              ) : null}
            </View>
            <View style={{ flex: 1 }}>
              <Text style={styles.toggleTitle}>Recurring</Text>
              <Text style={[text.meta, { marginTop: 2 }]}>
                Auto-create this every cycle. Uncheck for a one-off.
              </Text>
            </View>
          </Pressable>

          {draft.isRecurring ? (
            <>
              <View style={styles.formField}>
                <Text style={text.label}>Frequency</Text>
                <Pressable
                  onPress={() => setFreqOpen((v) => !v)}
                  style={styles.selectBoxVoice}
                >
                  <Text style={styles.selectValueVoice}>
                    {freqLabel(draft.frequency)}
                  </Text>
                  <SymbolView
                    name={{
                      ios: freqOpen ? "chevron.up" : "chevron.down",
                      android: freqOpen ? "expand_less" : "expand_more",
                      web: freqOpen ? "expand_less" : "expand_more",
                    }}
                    tintColor={colors.onSurfaceVariant}
                    size={14}
                  />
                </Pressable>
                {freqOpen ? (
                  <View style={styles.freqList}>
                    {FREQUENCIES.map((f) => (
                      <Pressable
                        key={f}
                        onPress={() => {
                          setDraft({ ...draft, frequency: f });
                          setFreqOpen(false);
                        }}
                        style={({ pressed }) => [
                          styles.freqRow,
                          pressed && {
                            backgroundColor: colors.surfaceContainerHigh,
                          },
                        ]}
                      >
                        <Text
                          style={[
                            styles.freqText,
                            draft.frequency === f && {
                              color: colors.primary,
                              fontWeight: "700",
                            },
                          ]}
                        >
                          {freqLabel(f)}
                        </Text>
                      </Pressable>
                    ))}
                  </View>
                ) : null}
              </View>

              <View style={styles.formField}>
                <Text style={text.label}>
                  Interval (every N {draft.frequency.replace("ly", "")}s)
                </Text>
                <TextInput
                  value={draft.interval}
                  onChangeText={(v) => setDraft({ ...draft, interval: v })}
                  style={styles.formInput}
                  keyboardType="number-pad"
                  maxLength={3}
                />
              </View>

              <Pressable
                onPress={() =>
                  setDraft({
                    ...draft,
                    logFirstOccurrence: !draft.logFirstOccurrence,
                  })
                }
                style={styles.toggleRowVoice}
              >
                <View
                  style={[
                    styles.checkboxVoice,
                    draft.logFirstOccurrence && styles.checkboxVoiceOn,
                  ]}
                >
                  {draft.logFirstOccurrence ? (
                    <Text style={styles.checkMarkVoice}>✓</Text>
                  ) : null}
                </View>
                <View style={{ flex: 1 }}>
                  <Text style={styles.toggleTitle}>
                    Log first occurrence
                  </Text>
                  <Text style={[text.meta, { marginTop: 2 }]}>
                    Include today's charge. Uncheck if it shouldn't post yet.
                  </Text>
                </View>
              </Pressable>
            </>
          ) : null}
    </ScrollView>
  );
}

function freqLabel(f: VoiceDraft["frequency"]): string {
  return f.charAt(0).toUpperCase() + f.slice(1);
}

// -- styles ------------------------------------------------------------------

const makeStyles = (colors: ColorPalette, text: TextStyles) =>
  StyleSheet.create({
  backdrop: {
    flex: 1,
    backgroundColor: "rgba(0,0,0,0.55)",
    justifyContent: "flex-end",
  },
  dismissArea: { flex: 1 },
  sheet: {
    backgroundColor: colors.surfaceContainerLow,
    borderTopLeftRadius: 28,
    borderTopRightRadius: 28,
    paddingHorizontal: spacing.xl,
    paddingTop: spacing.lg,
    paddingBottom: spacing.xxl,
    minHeight: 460,
  },
  handle: {
    alignSelf: "center",
    width: 44,
    height: 5,
    borderRadius: radius.pill,
    backgroundColor: colors.outlineVariant,
    marginBottom: spacing.lg,
  },
  closeButton: {
    position: "absolute",
    top: spacing.lg,
    right: spacing.lg,
    padding: spacing.sm,
    zIndex: 5,
  },

  heading: {
    fontSize: 26,
    fontWeight: "800",
    color: colors.onSurface,
    textAlign: "center",
    letterSpacing: -0.5,
  },
  subheading: {
    ...text.label,
    color: colors.primary,
    textAlign: "center",
    marginTop: 4,
  },

  waveform: {
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "center",
    gap: spacing.sm,
    marginTop: spacing.xxl,
    height: 100,
  },
  waveformBar: {
    width: 6,
    height: 80,
    borderRadius: radius.pill,
    backgroundColor: colors.primary,
  },

  micButton: {
    width: 80,
    height: 80,
    borderRadius: radius.pill,
    backgroundColor: colors.primary,
    alignItems: "center",
    justifyContent: "center",
    shadowColor: colors.primary,
    shadowOpacity: 0.4,
    shadowRadius: 16,
    shadowOffset: { width: 0, height: 8 },
    elevation: 8,
  },
  micLabel: {
    ...text.label,
    color: colors.primary,
    marginTop: spacing.md,
  },

  permissionText: {
    ...text.body,
    color: colors.onSurfaceVariant,
    textAlign: "center",
    marginTop: spacing.xxl,
    paddingHorizontal: spacing.lg,
  },

  resultWrap: {
    marginTop: spacing.xxl,
    gap: spacing.lg,
  },
  transcript: {
    fontSize: 16,
    fontStyle: "italic",
    color: colors.onSurfaceVariant,
    textAlign: "center",
    lineHeight: 22,
  },
  txnPreview: {
    backgroundColor: colors.surfaceContainer,
    borderRadius: radius.md,
    padding: spacing.lg,
    gap: spacing.sm,
  },
  txnPreviewRow: {
    flexDirection: "row",
    alignItems: "baseline",
    justifyContent: "space-between",
  },
  txnPreviewMerchant: {
    fontSize: 22,
    fontWeight: "700",
    color: colors.onSurface,
  },
  txnPreviewAmount: {
    fontSize: 24,
    fontWeight: "800",
    color: colors.onSurface,
    letterSpacing: -0.5,
  },
  recurringFooter: { ...text.meta, marginTop: 6 },
  errorInline: {
    color: colors.error,
    textAlign: "center",
    fontSize: 14,
    fontWeight: "500",
  },

  actionsCol: {
    marginTop: spacing.lg,
    gap: spacing.sm,
  },
  actionsRow: {
    flexDirection: "row",
    gap: spacing.sm,
  },
  actionPrimary: {
    backgroundColor: colors.primary,
    borderRadius: radius.md,
    paddingVertical: spacing.md,
    alignItems: "center",
    justifyContent: "center",
    minHeight: 48,
  },
  actionPrimaryText: {
    color: colors.onPrimary,
    fontSize: 14,
    fontWeight: "800",
    letterSpacing: 0.5,
    textTransform: "uppercase",
  },
  actionGhost: {
    flex: 1,
    flexDirection: "row",
    gap: 6,
    alignItems: "center",
    justifyContent: "center",
    borderRadius: radius.md,
    paddingVertical: spacing.md,
    borderWidth: 1,
    borderColor: colors.outline,
  },
  actionGhostText: {
    color: colors.onSurfaceVariant,
    fontSize: 12,
    fontWeight: "700",
    letterSpacing: 0.6,
    textTransform: "uppercase",
  },
  actionSecondary: {
    flex: 1,
    backgroundColor: colors.error + "1A",
    borderRadius: radius.md,
    paddingVertical: spacing.md,
    alignItems: "center",
    justifyContent: "center",
  },
  actionSecondaryText: {
    color: colors.error,
    fontSize: 12,
    fontWeight: "800",
    letterSpacing: 0.6,
    textTransform: "uppercase",
  },

  formScroll: { maxHeight: 380, marginTop: spacing.md },
  formScrollContent: { gap: spacing.md, paddingBottom: spacing.sm },
  formField: { gap: 6 },
  formInput: {
    backgroundColor: colors.surfaceContainerHigh,
    borderRadius: radius.md,
    paddingHorizontal: spacing.md,
    paddingVertical: 10,
    color: colors.onSurface,
    fontSize: 15,
  },

  segment: {
    flexDirection: "row",
    backgroundColor: colors.surfaceContainerHigh,
    borderRadius: radius.md,
    padding: 3,
    gap: 3,
  },
  segmentBtn: {
    flex: 1,
    paddingVertical: 8,
    borderRadius: radius.sm,
    alignItems: "center",
  },
  segmentBtnActive: { backgroundColor: colors.primary },
  segmentText: {
    fontSize: 13,
    fontWeight: "700",
    color: colors.onSurfaceVariant,
  },
  segmentTextActive: { color: colors.onPrimary },

  toggleRowVoice: {
    flexDirection: "row",
    alignItems: "flex-start",
    gap: spacing.sm,
    paddingVertical: spacing.sm,
  },
  checkboxVoice: {
    width: 22,
    height: 22,
    borderRadius: 4,
    borderWidth: 2,
    borderColor: colors.outline,
    alignItems: "center",
    justifyContent: "center",
    marginTop: 1,
  },
  checkboxVoiceOn: {
    backgroundColor: colors.primary,
    borderColor: colors.primary,
  },
  checkMarkVoice: { color: colors.onPrimary, fontSize: 14, fontWeight: "900" },
  toggleTitle: {
    fontSize: 14,
    color: colors.onSurface,
    fontWeight: "700",
  },

  selectBoxVoice: {
    backgroundColor: colors.surfaceContainerHigh,
    borderRadius: radius.md,
    paddingHorizontal: spacing.md,
    paddingVertical: 10,
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "space-between",
  },
  selectValueVoice: { color: colors.onSurface, fontSize: 15, fontWeight: "600" },
  freqList: {
    marginTop: 4,
    backgroundColor: colors.surfaceContainerLow,
    borderRadius: radius.md,
    overflow: "hidden",
  },
  freqRow: {
    paddingVertical: 12,
    paddingHorizontal: spacing.md,
  },
  freqText: { color: colors.onSurface, fontSize: 14 },
  });
