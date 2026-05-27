const ACCESS_KEY = "fivo:access_token";
const REFRESH_KEY = "fivo:refresh_token";

const inMemory: { access: string | null; refresh: string | null } = {
  access: null,
  refresh: null,
};

const hasStorage = typeof window !== "undefined" && !!window.localStorage;

export function getAccessToken(): string | null {
  return hasStorage ? window.localStorage.getItem(ACCESS_KEY) : inMemory.access;
}

export function getRefreshToken(): string | null {
  return hasStorage ? window.localStorage.getItem(REFRESH_KEY) : inMemory.refresh;
}

export function setTokens(access: string, refresh: string): void {
  if (hasStorage) {
    window.localStorage.setItem(ACCESS_KEY, access);
    window.localStorage.setItem(REFRESH_KEY, refresh);
  } else {
    inMemory.access = access;
    inMemory.refresh = refresh;
  }
}

export function clearTokens(): void {
  if (hasStorage) {
    window.localStorage.removeItem(ACCESS_KEY);
    window.localStorage.removeItem(REFRESH_KEY);
  } else {
    inMemory.access = null;
    inMemory.refresh = null;
  }
}
