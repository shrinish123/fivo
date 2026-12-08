import { useAgentStore } from "@fivo/store";

/**
 * Drop what the signed-in account left in memory. Called whenever the
 * account changes (sign in, sign up, the demo, sign out): pages move with
 * client-side navigation, so without this the next account's Assistant
 * would open on the last one's conversation.
 */
export function clearAccountState(): void {
  useAgentStore.getState().reset();
}
