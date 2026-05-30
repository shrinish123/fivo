// Token storage with a pluggable persistent backend.
//
// Web (default, auto-detected): sync localStorage. Reads + writes are
// instantaneous and survive page reloads.
//
// Mobile (React Native): call `configureTokenStorage` at app boot with a
// thin SecureStore-backed adapter and the already-hydrated tokens. After
// that, the sync getters return values from the in-memory cache while
// writes fire-and-forget to SecureStore in the background.
//
// Non-browser fallback (SSR, tests): in-memory only. No persistence.

const ACCESS_KEY = "fivo:access_token";
const REFRESH_KEY = "fivo:refresh_token";

// In-memory cache. Always present; sync reads come from here.
const inMemory: { access: string | null; refresh: string | null } = {
  access: null,
  refresh: null,
};

type PersistBackend = {
  /** Optional sync-or-async write. Failures are swallowed. */
  save?: (access: string, refresh: string) => Promise<void> | void;
  /** Optional sync-or-async delete. Failures are swallowed. */
  clear?: () => Promise<void> | void;
};

let backend: PersistBackend = {};

// Auto-init browser backend if window.localStorage is available.
if (typeof window !== "undefined" && window.localStorage) {
  backend = {
    save: (a, r) => {
      window.localStorage.setItem(ACCESS_KEY, a);
      window.localStorage.setItem(REFRESH_KEY, r);
    },
    clear: () => {
      window.localStorage.removeItem(ACCESS_KEY);
      window.localStorage.removeItem(REFRESH_KEY);
    },
  };
  // Sync-hydrate the cache from localStorage on first import.
  inMemory.access = window.localStorage.getItem(ACCESS_KEY);
  inMemory.refresh = window.localStorage.getItem(REFRESH_KEY);
}

/**
 * Swap in a custom persistence backend (e.g. expo-secure-store on RN).
 * `hydrated` is the tokens you already loaded asynchronously — the
 * library can't read them itself because it doesn't know about your
 * platform's async APIs.
 */
export function configureTokenStorage(
  newBackend: PersistBackend,
  hydrated?: { access: string | null; refresh: string | null },
): void {
  backend = newBackend;
  if (hydrated) {
    inMemory.access = hydrated.access;
    inMemory.refresh = hydrated.refresh;
  }
}

export function getAccessToken(): string | null {
  return inMemory.access;
}

export function getRefreshToken(): string | null {
  return inMemory.refresh;
}

export function setTokens(access: string, refresh: string): void {
  inMemory.access = access;
  inMemory.refresh = refresh;
  const r = backend.save?.(access, refresh);
  // Backend may return a Promise; swallow rejections so a write failure
  // doesn't crash the caller (which is typically inside a request flow).
  if (r && typeof (r as Promise<void>).catch === "function") {
    (r as Promise<void>).catch(() => {});
  }
}

export function clearTokens(): void {
  inMemory.access = null;
  inMemory.refresh = null;
  const r = backend.clear?.();
  if (r && typeof (r as Promise<void>).catch === "function") {
    (r as Promise<void>).catch(() => {});
  }
}
