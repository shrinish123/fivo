// Client-side Sentry init. Next.js 16 runs this file automatically
// before the app becomes interactive when placed at `src/` root.
//
// Two independent gates keep dev errors out of the production project:
//   1. `NODE_ENV === "development"` (next dev / dev server) → no-op.
//   2. Empty `NEXT_PUBLIC_SENTRY_DSN` → no-op.
//
// Both are required to enable. Belt-and-suspenders so a stale
// `.env.local` containing the prod DSN can't pollute the project
// during `next dev`.

import * as Sentry from "@sentry/nextjs";

const DSN = process.env.NEXT_PUBLIC_SENTRY_DSN ?? "";
const IS_DEV = process.env.NODE_ENV === "development";

if (DSN && !IS_DEV) {
  Sentry.init({
    dsn: DSN,
    environment: process.env.NEXT_PUBLIC_SENTRY_ENVIRONMENT ?? "production",
    // 10% trace sampling — same convention as mobile + backend to keep
    // the free-tier quota predictable across all three surfaces.
    tracesSampleRate: 0.1,
    // PII off for the same reason as backend: finance app, user IPs +
    // emails are sensitive. Attach user_id manually via Sentry.setUser
    // after auth if we want richer context.
    sendDefaultPii: false,
  });
}

// Next.js App Router calls this on every navigation transition. The
// Sentry SDK uses it to start a new span for the navigation so traces
// stitch correctly across page changes. Required as of @sentry/nextjs
// 9.x; without it the SDK warns at build time and we lose navigation
// timing data.
export const onRouterTransitionStart = Sentry.captureRouterTransitionStart;
