// Server-side Sentry init. Next.js 16 calls `register()` once per
// runtime (Node.js for SSR/API routes, Edge for middleware/edge
// runtime). We attach Sentry to whichever runtime fired the call.
//
// Same dev-protection gates as instrumentation-client: requires
// non-dev NODE_ENV plus a present SENTRY_DSN.

import * as Sentry from "@sentry/nextjs";

const DSN = process.env.SENTRY_DSN ?? "";
const IS_DEV = process.env.NODE_ENV === "development";

export async function register(): Promise<void> {
  if (!DSN || IS_DEV) return;

  const baseConfig = {
    dsn: DSN,
    environment: process.env.SENTRY_ENVIRONMENT ?? "production",
    tracesSampleRate: 0.1,
    sendDefaultPii: false,
  };

  // `NEXT_RUNTIME` is set by Next at boot to "nodejs" or "edge". Skip
  // the import for the wrong runtime so we don't drag node-only deps
  // into the edge bundle.
  if (process.env.NEXT_RUNTIME === "nodejs") {
    Sentry.init(baseConfig);
  } else if (process.env.NEXT_RUNTIME === "edge") {
    Sentry.init(baseConfig);
  }
}

// Forward errors from `nextjs-router-not-found` and rendering pipelines
// to Sentry. Required for App Router error capture in Next.js 15+.
export const onRequestError = Sentry.captureRequestError;
