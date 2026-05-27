"use client";

import { createContext, useCallback, useContext, useState } from "react";
import { VoiceModal } from "./voice-modal";

export type VoiceMode = "command" | "chat";

export interface OpenVoiceOptions {
  /** "command" (default) → /voice/command (creates a transaction).
   *  "chat" → /voice/transcribe; the resulting text is handed back via
   *  `onTranscript` so the caller can use it as a chat message. */
  mode?: VoiceMode;
  onTranscript?: (text: string) => void;
}

interface VoiceContextValue {
  openVoice: (opts?: OpenVoiceOptions) => void;
  /** Bump this counter to invalidate caches after a voice-created or
   *  -discarded transaction. */
  refreshTick: number;
}

const VoiceContext = createContext<VoiceContextValue>({
  openVoice: () => {},
  refreshTick: 0,
});

export function useVoice() {
  return useContext(VoiceContext);
}

export function VoiceProvider({ children }: { children: React.ReactNode }) {
  const [open, setOpen] = useState(false);
  const [mode, setMode] = useState<VoiceMode>("command");
  const [refreshTick, setRefreshTick] = useState(0);
  // Wrap in object so React's functional setState doesn't try to call it.
  const [transcriptHandler, setTranscriptHandler] = useState<{
    fn: ((text: string) => void) | null;
  }>({ fn: null });

  const openVoice = useCallback((opts: OpenVoiceOptions = {}) => {
    setMode(opts.mode ?? "command");
    setTranscriptHandler({ fn: opts.onTranscript ?? null });
    setOpen(true);
  }, []);

  const closeVoice = useCallback(() => {
    setOpen(false);
    setTranscriptHandler({ fn: null });
  }, []);

  const bumpRefresh = useCallback(() => setRefreshTick((n) => n + 1), []);

  return (
    <VoiceContext.Provider value={{ openVoice, refreshTick }}>
      {children}
      <VoiceModal
        open={open}
        mode={mode}
        onClose={closeVoice}
        onTranscript={transcriptHandler.fn}
        onTransactionCreated={bumpRefresh}
        onTransactionDiscarded={bumpRefresh}
      />
    </VoiceContext.Provider>
  );
}
