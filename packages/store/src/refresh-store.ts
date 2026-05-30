import { create } from "zustand";

/**
 * Global "something changed" tick. Any place that mutates server-side
 * state (voice command creating a transaction, edit/delete actions,
 * recurring toggles, etc.) calls `bump()`. Screens that display server
 * data subscribe to `tick` via the hook and pass it into their effect
 * deps so they re-fetch whenever it changes.
 *
 * Using a number instead of a boolean lets multiple bumps in quick
 * succession still register as distinct re-fetch triggers.
 */
interface RefreshState {
  tick: number;
  bump: () => void;
}

export const useRefreshStore = create<RefreshState>((set) => ({
  tick: 0,
  bump: () => set((s) => ({ tick: s.tick + 1 })),
}));
