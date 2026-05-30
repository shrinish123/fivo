// Bootstraps @fivo/api's token storage on RN.
//
// Web uses localStorage automatically (the package auto-detects). On
// mobile we have to load the tokens from SecureStore asynchronously
// and then tell the package about the persistent backend so subsequent
// setTokens / clearTokens calls write through.
//
// Call this once during app startup BEFORE any auth-guarded screen
// renders. The exported promise resolves once the cache is hydrated;
// `<AuthGate>` (see app/_layout.tsx) awaits it before showing children.

import { configureTokenStorage } from "@fivo/api";
import * as SecureStore from "expo-secure-store";

// SecureStore keys must match /^[A-Za-z0-9._-]+$/ — colons are rejected
// with "Invalid key provided to SecureStore", which silently broke every
// read AND write and forced a fresh login on every reload.
const ACCESS_KEY = "fivo_access_token";
const REFRESH_KEY = "fivo_refresh_token";

export async function bootstrapAuth(): Promise<void> {
  let access: string | null = null;
  let refresh: string | null = null;
  try {
    [access, refresh] = await Promise.all([
      SecureStore.getItemAsync(ACCESS_KEY),
      SecureStore.getItemAsync(REFRESH_KEY),
    ]);
    console.log("[auth] hydrated", {
      hasAccess: !!access,
      accessLen: access?.length ?? 0,
      hasRefresh: !!refresh,
    });
  } catch (err) {
    // Without this log we were swallowing every SecureStore read failure
    // and presenting them as "user is logged out", forcing a re-login on
    // every reload.
    console.warn("[auth] SecureStore READ failed:", err);
  }

  configureTokenStorage(
    {
      save: async (a, r) => {
        try {
          await Promise.all([
            SecureStore.setItemAsync(ACCESS_KEY, a),
            SecureStore.setItemAsync(REFRESH_KEY, r),
          ]);
          console.log("[auth] persisted to SecureStore", {
            accessLen: a.length,
          });
        } catch (err) {
          // Surface so we can spot it; the previous fire-and-forget would
          // silently lose tokens on every login.
          console.warn("[auth] SecureStore WRITE failed:", err);
          throw err;
        }
      },
      clear: async () => {
        try {
          await Promise.all([
            SecureStore.deleteItemAsync(ACCESS_KEY),
            SecureStore.deleteItemAsync(REFRESH_KEY),
          ]);
        } catch (err) {
          console.warn("[auth] SecureStore CLEAR failed:", err);
        }
      },
    },
    { access, refresh },
  );
}
