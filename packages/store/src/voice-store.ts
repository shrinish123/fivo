import { create } from "zustand";

interface VoiceState {
  isListening: boolean;
  transcript: string;
  startListening: () => void;
  stopListening: () => void;
  setTranscript: (text: string) => void;
  reset: () => void;
}

export const useVoiceStore = create<VoiceState>((set) => ({
  isListening: false,
  transcript: "",
  startListening: () => set({ isListening: true, transcript: "" }),
  stopListening: () => set({ isListening: false }),
  setTranscript: (text) => set({ transcript: text }),
  reset: () => set({ isListening: false, transcript: "" }),
}));
