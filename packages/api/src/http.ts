/**
 * One axios instance, two interceptors, zero per-call-site auth code.
 *
 * - Request interceptor stamps `Authorization: Bearer <access>` from token
 *   storage, except when the call has `_skipAuth: true`.
 * - Response interceptor on 401: pause, call /auth/refresh once (deduped),
 *   replay the original request with the new token. If the refresh itself
 *   fails, tokens are cleared and the original ApiError is thrown.
 *
 * Anything that touches `http.get / post / patch / delete / request` gets
 * refresh-on-expiry for free. SSE/streaming endpoints don't go through
 * axios (they're a browser-fetch concern); they call `ensureFreshToken()`
 * directly so they get the same behavior without duplicating logic.
 */

import axios, {
  type AxiosInstance,
  type AxiosRequestConfig,
  type InternalAxiosRequestConfig,
} from "axios";
import { z } from "zod";

import { deviceTimezone } from "./device";
import { tokenResponse } from "./schemas/user";
import { clearTokens, getAccessToken, getRefreshToken, setTokens } from "./tokens";

// Next.js replaces `process.env.NEXT_PUBLIC_*` with a literal string at build
// time — but ONLY if the access is the bare `process.env.NEXT_PUBLIC_FOO`
// pattern. Optional chaining (`process?.env?.NEXT_PUBLIC_FOO`) defeats the
// replacement: the bundler doesn't match the modified AST and you end up
// with `undefined` in the prod bundle. Access it directly here.
//
// `process.env` is provided in every context this package runs in:
// Next.js dev server, vitest, and the static-export prod build (where
// webpack/turbopack's DefinePlugin inlines the value).
declare const process: { env: Record<string, string | undefined> };

const DEFAULT_BASE = "http://localhost:8000/api/v1";
// Both Next.js and Expo statically replace their respective `process.env.*`
// references at build time. Check both so a single `@fivo/api` consumes the
// right value on each platform:
//   - apps/web: NEXT_PUBLIC_API_URL  (declared in GitHub Actions / .env.local)
//   - apps/mobile: EXPO_PUBLIC_API_URL  (declared in apps/mobile/.env)
export const BASE_URL =
  process.env.NEXT_PUBLIC_API_URL ||
  process.env.EXPO_PUBLIC_API_URL ||
  DEFAULT_BASE;

export class ApiError extends Error {
  constructor(
    public status: number,
    public code: string,
    message: string,
  ) {
    super(message);
    this.name = "ApiError";
  }
}

// Augment axios's config so callers can opt-out of auth + mark retries.
interface FivoRequestConfig extends InternalAxiosRequestConfig {
  _skipAuth?: boolean;
  _retried?: boolean;
}

export const http: AxiosInstance = axios.create({
  baseURL: BASE_URL,
  // We parse error payloads ourselves; let axios resolve on any status.
  validateStatus: () => true,
});

// --- request interceptor: attach token --------------------------------------

const TIMEZONE_HEADER = "X-Timezone";

http.interceptors.request.use((config) => {
  const cfg = config as FivoRequestConfig;
  if (!cfg._skipAuth) {
    const token = getAccessToken();
    if (token) cfg.headers.Authorization = `Bearer ${token}`;
    // Where the device is, so an account still on the default timezone
    // counts its days correctly without signing in again.
    const timezone = deviceTimezone();
    if (timezone) cfg.headers[TIMEZONE_HEADER] = timezone;
  }
  return cfg;
});

// --- shared refresh -------------------------------------------------------

let refreshPromise: Promise<string | null> | null = null;

export async function ensureFreshToken(): Promise<string | null> {
  if (refreshPromise) return refreshPromise;
  const rt = getRefreshToken();
  if (!rt) return null;

  refreshPromise = (async () => {
    try {
      // Hit /auth/refresh directly with axios (skipping interceptors so a
      // 401 here doesn't re-enter this function).
      const res = await axios.post(
        `${BASE_URL}/auth/refresh`,
        { refresh_token: rt },
        { headers: { "Content-Type": "application/json" } },
      );
      if (res.status < 200 || res.status >= 300) {
        clearTokens();
        return null;
      }
      const parsed = tokenResponse.parse(res.data);
      setTokens(parsed.access_token, parsed.refresh_token);
      return parsed.access_token;
    } catch {
      clearTokens();
      return null;
    } finally {
      refreshPromise = null;
    }
  })();
  return refreshPromise;
}

// --- response interceptor: 401 → refresh → retry ----------------------------

http.interceptors.response.use(async (response) => {
  const cfg = response.config as FivoRequestConfig;
  if (response.status === 401 && !cfg._skipAuth && !cfg._retried) {
    const fresh = await ensureFreshToken();
    if (!fresh) {
      throw new ApiError(401, "UNAUTHORIZED", "Session expired");
    }
    cfg._retried = true;
    cfg.headers.Authorization = `Bearer ${fresh}`;
    return http.request(cfg);
  }
  if (response.status >= 400) {
    throw apiErrorFromAxiosResponse({ ...response, data: await blobErrorBody(response.data) });
  }
  return response;
});

// Downloads ask for a Blob, so their error JSON arrives as one too.
async function blobErrorBody(data: unknown): Promise<unknown> {
  if (typeof Blob === "undefined" || !(data instanceof Blob)) return data;
  try {
    return JSON.parse(await data.text());
  } catch {
    return undefined;
  }
}

function apiErrorFromAxiosResponse(res: { status: number; data: unknown; statusText?: string }): ApiError {
  const data = res.data as { detail?: unknown } | string | undefined;
  const detail = typeof data === "object" && data ? data.detail : data;
  // FastAPI request validation: [{loc, msg, type}, …]. Show the first.
  if (Array.isArray(detail)) {
    const msg = (detail[0] as { msg?: string } | undefined)?.msg;
    return new ApiError(
      res.status,
      "VALIDATION_ERROR",
      msg ? msg.replace(/^Value error, /, "") : (res.statusText ?? "Request failed"),
    );
  }
  if (detail && typeof detail === "object") {
    const d = detail as { code?: string; message?: string };
    return new ApiError(
      res.status,
      d.code ?? "ERROR",
      d.message ?? res.statusText ?? "Request failed",
    );
  }
  return new ApiError(
    res.status,
    "ERROR",
    typeof detail === "string" ? detail : res.statusText ?? "Request failed",
  );
}

// --- convenience wrappers --------------------------------------------------

export interface FivoRequestOptions extends AxiosRequestConfig {
  /** Skip auth header — for public endpoints like /auth/login. */
  skipAuth?: boolean;
}

export async function httpJson<S extends z.ZodTypeAny | undefined = undefined>(
  config: FivoRequestOptions & { schema?: S },
): Promise<S extends z.ZodTypeAny ? z.infer<S> : unknown> {
  const { skipAuth, schema, ...rest } = config;
  const res = await http.request({
    ...rest,
    // Pass our private flag through to the interceptor
    ...(skipAuth ? { _skipAuth: true } : {}),
  } as FivoRequestConfig);
  if (res.status === 204) return undefined as never;
  return schema ? schema.parse(res.data) : (res.data as never);
}

/**
 * Authed wrapper around the browser's fetch() for the few cases axios doesn't
 * fit well — SSE streaming. Implements the SAME 401 → refresh → retry behavior
 * as the axios interceptor so behavior stays consistent.
 */
export async function authedSSEFetch(
  url: string,
  init: RequestInit = {},
  retried = false,
): Promise<Response> {
  const token = getAccessToken();
  const headers = new Headers(init.headers);
  if (token) headers.set("Authorization", `Bearer ${token}`);
  const timezone = deviceTimezone();
  if (timezone) headers.set(TIMEZONE_HEADER, timezone);
  const res = await fetch(url, { ...init, headers });
  if (res.status === 401 && !retried) {
    const fresh = await ensureFreshToken();
    if (!fresh) throw new ApiError(401, "UNAUTHORIZED", "Session expired");
    return authedSSEFetch(url, init, true);
  }
  return res;
}
