import { useAgentStore, useSearchStore } from "@fivo/store";
import { useSyncExternalStore } from "react";

// Set while the browser is signed in to a "Try Fivo" sample account.
const DEMO_KEY = "fivo:demo";

/**
 * Drop what the signed-in account left behind in this browser. Called
 * whenever the account changes (sign in, sign up, the demo, sign out):
 * pages move with client-side navigation, so without this the next
 * account's Assistant would open on the last one's conversation.
 */
export function clearAccountState(): void {
  useAgentStore.getState().reset();
  useSearchStore.getState().setQuery("");
  try {
    window.localStorage.removeItem(DEMO_KEY);
  } catch {
    // Storage can be blocked; there is nothing kept there to drop then.
  }
}

/** Note that the session just started is the demo's. */
export function markDemoSession(): void {
  try {
    window.localStorage.setItem(DEMO_KEY, "1");
  } catch {
    // Without storage the visitor is treated as signed in to a real account.
  }
}

/** Whether this browser is signed in to the demo, not a real account. */
export function inDemoSession(): boolean {
  try {
    return window.localStorage.getItem(DEMO_KEY) === "1";
  } catch {
    return false;
  }
}

function onStorage(changed: () => void): () => void {
  window.addEventListener("storage", changed);
  return () => window.removeEventListener("storage", changed);
}

/** {@link inDemoSession} for rendering: false on the server and until
 * the page has hydrated. */
export function useInDemoSession(): boolean {
  return useSyncExternalStore(onStorage, inDemoSession, () => false);
}
